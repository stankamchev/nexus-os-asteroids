// SPDX-License-Identifier: MIT
//
// Nexus-OS: VA-API driver for the phone's video chip.
//
// Programs such as Brave only know VA-API; the chip (kernel driver "iris") is a
// V4L2 stateful decoder. This file translates between the two, for VP9 and H.264.
//
// VA-API says into which surface each picture goes, V4L2 does not. The chip
// keeps its own copies of the reference pictures, so it is enough to offer it
// exactly one surface at a time and to wait for the picture.
//
// A hidden picture (VP9 show_frame = 0) gives no output on a V4L2 decoder, but
// the program may show its surface later. So a "show existing frame" header is
// put behind it, which makes the chip write it out.
//
// H.264 comes without its two headers (SPS, PPS), only with their values, so they
// are written again here. VA-API wants each picture at once, in decoding order; the
// program sorts them. The chip does that only when told to (display delay 0), which
// needs patch 0006 of linux-nexus-asteroids. Without it H.264 is not offered.
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <drm/drm.h>
#include <drm/drm_fourcc.h>
#include <drm/msm_drm.h>
#include <linux/dma-buf.h>
#include <linux/videodev2.h>
#include <va/va.h>
#include <va/va_backend.h>
#include <va/va_dec_vp9.h>
#include <va/va_drmcommon.h>

#define EXPORT __attribute__((visibility("default")))
#define ALIGN(x, a) (((x) + (a) - 1) & ~((a) - 1))
#define OUT V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE
#define CAP V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE
#define NIN 4          // bitstream buffers
#define NSLOT 32       // most pictures a V4L2 queue takes
#define MAXW 4096
#define MAXH 2304
#define WAIT_MS 1000

static bool debug;
static void say(const char *f, ...) {
	if (!debug) return;
	struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
	char b[400]; int n = snprintf(b, sizeof b, "nexus-va %ld.%03ld ", (long)t.tv_sec % 1000, t.tv_nsec / 1000000);
	va_list a; va_start(a, f); vsnprintf(b + n, sizeof b - n, f, a); va_end(a);
	fprintf(stderr, "%s\n", b);
}

// ---- the decoder device ------------------------------------------------------

static bool find_node(char *out, size_t n) {
	DIR *d = opendir("/sys/class/video4linux"); if (!d) return false;
	bool ok = false; struct dirent *e;
	while (!ok && (e = readdir(d))) {
		char p[300], name[64] = "";
		if (strncmp(e->d_name, "video", 5)) continue;
		snprintf(p, sizeof p, "/sys/class/video4linux/%s/name", e->d_name);
		int f = open(p, O_RDONLY | O_CLOEXEC); if (f < 0) continue;
		ssize_t r = read(f, name, sizeof name - 1); close(f);
		if (r > 0 && !strncmp(name, "qcom-iris-decoder", 17)) { snprintf(out, n, "/dev/%s", e->d_name); ok = true; }
	}
	closedir(d); return ok;
}

static int open_decoder(const char *dev) {
	char p[300];
	if (dev && *dev) return open(dev, O_RDWR | O_NONBLOCK | O_CLOEXEC);
	if (!find_node(p, sizeof p)) return -1;
	return open(p, O_RDWR | O_NONBLOCK | O_CLOEXEC);
}

// ---- objects -----------------------------------------------------------------

enum { CONFIG = 1, SURFACE, CONTEXT, BUFFER, IMAGE };
struct surface { int w, h, stride, lines; size_t size; int fd; uint8_t *map; };
struct config { VAProfile profile; };
struct h264 {
	VAPictureParameterBufferH264 pic; VAIQMatrixBufferH264 iq; bool has_pic, has_iq;
	VASliceParameterBufferH264 *sl; unsigned nsl;      // of the slice data that follows
	uint8_t refs[256][2];                              // PPS number -> usual count of references, minus 1
	uint8_t sent[1024]; size_t nsent;                  // headers the chip has
};
struct buffer { VABufferType type; unsigned size, num; void *data; VASurfaceID surf_id; };
struct image { VAImage va; };
struct context {
	int fd; bool streaming; uint64_t seq;
	uint8_t *in[NIN]; size_t inlen[NIN]; int nin; bool busy[NIN];
	int ncap; struct { VASurfaceID id; uint64_t used; } slot[NSLOT];
	bool h264, idr; unsigned pps; struct h264 h; VASurfaceID target; uint8_t *bits; size_t nbits, abits; bool failed;
};
struct driver { int drm; char node[300]; pthread_mutex_t lock; struct { int kind; void *p; } *obj; unsigned nobj; };
#define D(ctx) ((struct driver *)(ctx)->pDriverData)

static VAGenericID add(struct driver *d, int kind, void *p) {
	unsigned i; pthread_mutex_lock(&d->lock);
	for (i = 1; i < d->nobj && d->obj[i].kind; i++);
	if (i >= d->nobj) {
		unsigned n = d->nobj ? d->nobj * 2 : 64; void *o = realloc(d->obj, n * sizeof *d->obj);
		if (!o) { pthread_mutex_unlock(&d->lock); return VA_INVALID_ID; }
		d->obj = o; memset(d->obj + d->nobj, 0, (n - d->nobj) * sizeof *d->obj); i = d->nobj ? d->nobj : 1; d->nobj = n;
	}
	d->obj[i].kind = kind; d->obj[i].p = p; pthread_mutex_unlock(&d->lock); return i;
}
static void *get(struct driver *d, int kind, VAGenericID id) {
	pthread_mutex_lock(&d->lock); void *p = id && id < d->nobj && d->obj[id].kind == kind ? d->obj[id].p : NULL;
	pthread_mutex_unlock(&d->lock); return p;
}
static void *take(struct driver *d, int kind, VAGenericID id) {
	pthread_mutex_lock(&d->lock); void *p = NULL;
	if (id && id < d->nobj && d->obj[id].kind == kind) { p = d->obj[id].p; d->obj[id].kind = 0; d->obj[id].p = NULL; }
	pthread_mutex_unlock(&d->lock); return p;
}

// ---- what the chip can do ----------------------------------------------------

static const VAProfile profiles[] = {VAProfileVP9Profile0, VAProfileH264ConstrainedBaseline, VAProfileH264Main, VAProfileH264High};
#define NPROF (int)(sizeof profiles / sizeof *profiles)
static bool known(VAProfile p) { for (int i = 0; i < NPROF; i++) if (profiles[i] == p) return true; return false; }
static bool no_delay(int fd) {
	struct v4l2_control on = {V4L2_CID_MPEG_VIDEO_DEC_DISPLAY_DELAY_ENABLE, 1}, zero = {V4L2_CID_MPEG_VIDEO_DEC_DISPLAY_DELAY, 0};
	return !ioctl(fd, VIDIOC_S_CTRL, &on) && !ioctl(fd, VIDIOC_S_CTRL, &zero);
}
static VAStatus QueryConfigProfiles(VADriverContextP c, VAProfile *l, int *n) {
	int fd = open_decoder(D(c)->node); bool h = fd >= 0 && no_delay(fd); if (fd >= 0) close(fd);
	*n = h ? NPROF : 1; memcpy(l, profiles, *n * sizeof *l); return VA_STATUS_SUCCESS;
}
static VAStatus QueryConfigEntrypoints(VADriverContextP c, VAProfile p, VAEntrypoint *l, int *n) {
	*n = 0; if (!known(p)) return VA_STATUS_ERROR_UNSUPPORTED_PROFILE;
	l[0] = VAEntrypointVLD; *n = 1; return VA_STATUS_SUCCESS;
}
static VAStatus GetConfigAttributes(VADriverContextP c, VAProfile p, VAEntrypoint e, VAConfigAttrib *l, int n) {
	for (int i = 0; i < n; i++) switch (l[i].type) {
		case VAConfigAttribRTFormat: l[i].value = VA_RT_FORMAT_YUV420; break;
		case VAConfigAttribMaxPictureWidth: l[i].value = MAXW; break;
		case VAConfigAttribMaxPictureHeight: l[i].value = MAXH; break;
		default: l[i].value = VA_ATTRIB_NOT_SUPPORTED;
	}
	return VA_STATUS_SUCCESS;
}
static VAStatus CreateConfig(VADriverContextP c, VAProfile p, VAEntrypoint e, VAConfigAttrib *l, int n, VAConfigID *id) {
	if (!known(p)) return VA_STATUS_ERROR_UNSUPPORTED_PROFILE;
	if (e != VAEntrypointVLD) return VA_STATUS_ERROR_UNSUPPORTED_ENTRYPOINT;
	for (int i = 0; i < n; i++) if (l[i].type == VAConfigAttribRTFormat && !(l[i].value & VA_RT_FORMAT_YUV420)) return VA_STATUS_ERROR_UNSUPPORTED_RT_FORMAT;
	struct config *g = calloc(1, sizeof *g); if (!g) return VA_STATUS_ERROR_ALLOCATION_FAILED;
	g->profile = p; *id = add(D(c), CONFIG, g);
	if (*id == VA_INVALID_ID) { free(g); return VA_STATUS_ERROR_ALLOCATION_FAILED; }
	return VA_STATUS_SUCCESS;
}
static VAStatus DestroyConfig(VADriverContextP c, VAConfigID id) { void *p = take(D(c), CONFIG, id); free(p); return p ? VA_STATUS_SUCCESS : VA_STATUS_ERROR_INVALID_CONFIG; }
static VAStatus QueryConfigAttributes(VADriverContextP c, VAConfigID id, VAProfile *p, VAEntrypoint *e, VAConfigAttrib *l, int *n) {
	struct config *g = get(D(c), CONFIG, id); if (!g) return VA_STATUS_ERROR_INVALID_CONFIG;
	*p = g->profile; *e = VAEntrypointVLD; l[0].type = VAConfigAttribRTFormat; l[0].value = VA_RT_FORMAT_YUV420; *n = 1; return VA_STATUS_SUCCESS;
}
static VAStatus QuerySurfaceAttributes(VADriverContextP c, VAConfigID id, VASurfaceAttrib *l, unsigned *n) {
	static const struct { VASurfaceAttribType t; int v; unsigned f; } a[] = {
		{VASurfaceAttribPixelFormat, VA_FOURCC_NV12, VA_SURFACE_ATTRIB_GETTABLE | VA_SURFACE_ATTRIB_SETTABLE},
		{VASurfaceAttribMinWidth, 96, VA_SURFACE_ATTRIB_GETTABLE}, {VASurfaceAttribMinHeight, 96, VA_SURFACE_ATTRIB_GETTABLE},
		{VASurfaceAttribMaxWidth, MAXW, VA_SURFACE_ATTRIB_GETTABLE}, {VASurfaceAttribMaxHeight, MAXH, VA_SURFACE_ATTRIB_GETTABLE},
		{VASurfaceAttribMemoryType, VA_SURFACE_ATTRIB_MEM_TYPE_VA | VA_SURFACE_ATTRIB_MEM_TYPE_DRM_PRIME_2, VA_SURFACE_ATTRIB_GETTABLE}};
	unsigned k = sizeof a / sizeof *a; if (!l) { *n = k; return VA_STATUS_SUCCESS; }
	if (*n < k) { *n = k; return VA_STATUS_ERROR_MAX_NUM_EXCEEDED; }
	for (unsigned i = 0; i < k; i++) { memset(&l[i], 0, sizeof l[i]); l[i].type = a[i].t; l[i].flags = a[i].f; l[i].value.type = VAGenericValueTypeInteger; l[i].value.value.i = a[i].v; }
	*n = k; return VA_STATUS_SUCCESS;
}

// ---- surfaces: graphics memory in the layout the chip writes -----------------

static void surface_free(struct surface *s) { if (!s) return; if (s->map) munmap(s->map, s->size); if (s->fd >= 0) close(s->fd); free(s); }
static struct surface *surface_new(struct driver *d, int w, int h) {
	struct surface *s = calloc(1, sizeof *s); if (!s) return NULL;
	s->w = w; s->h = h; s->stride = ALIGN(w, 128); s->lines = ALIGN(h, 32); s->fd = -1;
	s->size = ALIGN((size_t)s->stride * (s->lines + ALIGN((s->lines + 1) / 2, 16)), 4096);
	struct drm_msm_gem_new g = {.size = s->size, .flags = MSM_BO_WC};
	if (ioctl(d->drm, DRM_IOCTL_MSM_GEM_NEW, &g)) { say("graphics memory: %s", strerror(errno)); free(s); return NULL; }
	struct drm_prime_handle p = {.handle = g.handle, .flags = DRM_RDWR | DRM_CLOEXEC, .fd = -1};
	int e = ioctl(d->drm, DRM_IOCTL_PRIME_HANDLE_TO_FD, &p); struct drm_gem_close k = {.handle = g.handle}; ioctl(d->drm, DRM_IOCTL_GEM_CLOSE, &k);
	if (e) { free(s); return NULL; }
	s->fd = p.fd; return s;
}
static VAStatus DestroySurfaces(VADriverContextP c, VASurfaceID *l, int n) { for (int i = 0; i < n; i++) surface_free(take(D(c), SURFACE, l[i])); return VA_STATUS_SUCCESS; }
static VAStatus CreateSurfaces2(VADriverContextP c, unsigned fmt, unsigned w, unsigned h, VASurfaceID *l, unsigned n, VASurfaceAttrib *a, unsigned na) {
	if (!(fmt & VA_RT_FORMAT_YUV420)) return VA_STATUS_ERROR_UNSUPPORTED_RT_FORMAT;
	if (!w || !h || w > MAXW || h > MAXH) return VA_STATUS_ERROR_RESOLUTION_NOT_SUPPORTED;
	for (unsigned i = 0; i < na; i++) {
		if (a[i].type == VASurfaceAttribMemoryType && a[i].value.value.i != VA_SURFACE_ATTRIB_MEM_TYPE_VA) return VA_STATUS_ERROR_UNSUPPORTED_MEMORY_TYPE;
		if (a[i].type == VASurfaceAttribPixelFormat && a[i].value.value.i != VA_FOURCC_NV12) return VA_STATUS_ERROR_UNSUPPORTED_RT_FORMAT;
	}
	for (unsigned i = 0; i < n; i++) {
		struct surface *s = surface_new(D(c), w, h);
		if (!s) { DestroySurfaces(c, l, i); return VA_STATUS_ERROR_ALLOCATION_FAILED; }
		l[i] = add(D(c), SURFACE, s);
		if (l[i] == VA_INVALID_ID) { surface_free(s); DestroySurfaces(c, l, i); return VA_STATUS_ERROR_ALLOCATION_FAILED; }
	}
	return VA_STATUS_SUCCESS;
}
static VAStatus CreateSurfaces(VADriverContextP c, int w, int h, int fmt, int n, VASurfaceID *l) { return CreateSurfaces2(c, fmt, w, h, l, n, NULL, 0); }
static VAStatus SyncSurface(VADriverContextP c, VASurfaceID id) { return get(D(c), SURFACE, id) ? VA_STATUS_SUCCESS : VA_STATUS_ERROR_INVALID_SURFACE; }
static VAStatus QuerySurfaceStatus(VADriverContextP c, VASurfaceID id, VASurfaceStatus *s) { *s = VASurfaceReady; return SyncSurface(c, id); }
static VAStatus ExportSurfaceHandle(VADriverContextP c, VASurfaceID id, uint32_t mem, uint32_t flags, void *out) {
	struct surface *s = get(D(c), SURFACE, id); VADRMPRIMESurfaceDescriptor *o = out;
	if (!s) return VA_STATUS_ERROR_INVALID_SURFACE;
	if (mem != VA_SURFACE_ATTRIB_MEM_TYPE_DRM_PRIME_2) return VA_STATUS_ERROR_UNSUPPORTED_MEMORY_TYPE;
	memset(o, 0, sizeof *o); int fd = fcntl(s->fd, F_DUPFD_CLOEXEC, 0); if (fd < 0) return VA_STATUS_ERROR_OPERATION_FAILED;
	o->fourcc = VA_FOURCC_NV12; o->width = s->w; o->height = s->h; o->num_objects = 1;
	o->objects[0].fd = fd; o->objects[0].size = s->size; o->objects[0].drm_format_modifier = DRM_FORMAT_MOD_LINEAR;
	uint32_t uv = s->stride * s->lines;
	if (flags & VA_EXPORT_SURFACE_COMPOSED_LAYERS) {
		o->num_layers = 1; o->layers[0].drm_format = DRM_FORMAT_NV12; o->layers[0].num_planes = 2;
		o->layers[0].offset[1] = uv; o->layers[0].pitch[0] = o->layers[0].pitch[1] = s->stride;
	} else {
		o->num_layers = 2; o->layers[0].drm_format = DRM_FORMAT_R8; o->layers[1].drm_format = DRM_FORMAT_GR88;
		for (int i = 0; i < 2; i++) { o->layers[i].num_planes = 1; o->layers[i].offset[0] = i ? uv : 0; o->layers[i].pitch[0] = s->stride; }
	}
	return VA_STATUS_SUCCESS;
}

// ---- decoding ----------------------------------------------------------------

static int xioctl(int fd, unsigned long r, void *a) { int e; do e = ioctl(fd, r, a); while (e < 0 && errno == EINTR); return e; }
#define TRY(r, a) ({ int _e = xioctl(x->fd, r, a); if (_e < 0) say(#r ": %s", strerror(errno)); _e; })

static void in_reclaim(struct context *x) {
	struct v4l2_plane p[1] = {0}; struct v4l2_buffer b = {.type = OUT, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = p};
	while (!xioctl(x->fd, VIDIOC_DQBUF, &b)) if (b.index < NIN) x->busy[b.index] = false;
}
static long ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000 + t.tv_nsec / 1000000; }

static bool in_queue(struct context *x, const uint8_t *hdr, size_t nhdr, const uint8_t *d, size_t n) {
	int i; long end = ms() + WAIT_MS;
	for (;;) {
		in_reclaim(x); for (i = 0; i < x->nin && x->busy[i]; i++);
		if (i < x->nin) break;
		if (ms() >= end) { say("the chip does not take data"); return false; }
		struct pollfd f = {x->fd, POLLOUT, 0}; poll(&f, 1, 50);
	}
	if (nhdr + n > x->inlen[i]) { say("picture data too large: %zu", nhdr + n); return false; }
	if (nhdr) memcpy(x->in[i], hdr, nhdr);
	memcpy(x->in[i] + nhdr, d, n); x->seq++;
	struct v4l2_plane p[1] = {{.bytesused = nhdr + n, .length = x->inlen[i]}};
	struct v4l2_buffer b = {.index = i, .type = OUT, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = p};
	b.timestamp.tv_sec = x->seq / 1000000; b.timestamp.tv_usec = x->seq % 1000000;
	if (TRY(VIDIOC_QBUF, &b)) return false;
	return x->busy[i] = true;
}
static bool cap_start(struct context *x, struct surface *s) {
	int t = CAP; if (x->streaming) TRY(VIDIOC_STREAMOFF, &t);
	struct v4l2_requestbuffers z = {.type = CAP, .memory = V4L2_MEMORY_DMABUF}; if (x->ncap) TRY(VIDIOC_REQBUFS, &z);
	x->streaming = false; x->ncap = 0; memset(x->slot, 0, sizeof x->slot);
	struct v4l2_format f = {.type = CAP}; if (TRY(VIDIOC_G_FMT, &f)) return false;
	f.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_NV12; if (TRY(VIDIOC_S_FMT, &f)) return false;
	struct v4l2_pix_format_mplane *m = &f.fmt.pix_mp;
	say("pictures %ux%u, line %u, size %u; surface line %d, %d lines, size %zu", m->width, m->height, m->plane_fmt[0].bytesperline, m->plane_fmt[0].sizeimage, s->stride, s->lines, s->size);
	if ((int)m->plane_fmt[0].bytesperline != s->stride || ALIGN((int)m->height, 32) != s->lines || m->plane_fmt[0].sizeimage > s->size) return false;
	struct v4l2_requestbuffers r = {.count = NSLOT, .type = CAP, .memory = V4L2_MEMORY_DMABUF}; if (TRY(VIDIOC_REQBUFS, &r)) return false;
	x->ncap = r.count > NSLOT ? NSLOT : r.count; if (TRY(VIDIOC_STREAMON, &t)) return false;
	return x->streaming = x->ncap > 0;
}
static bool cap_queue(struct context *x, VASurfaceID id, struct surface *s) {
	int k = -1; for (int i = 0; i < x->ncap; i++) if (x->slot[i].id == id) k = i;      // same slot again: no new mapping
	if (k < 0) { k = 0; for (int i = 1; i < x->ncap; i++) if (x->slot[i].used < x->slot[k].used) k = i; }
	x->slot[k].id = id; x->slot[k].used = x->seq;
	struct v4l2_plane p[1] = {{.length = s->size}}; p[0].m.fd = s->fd;
	struct v4l2_buffer b = {.index = k, .type = CAP, .memory = V4L2_MEMORY_DMABUF, .length = 1, .m.planes = p};
	return !TRY(VIDIOC_QBUF, &b);
}
static bool decode(struct context *x, VASurfaceID id, struct surface *s, const uint8_t *hdr, size_t nhdr, const uint8_t *d, size_t n, bool hidden) {
	if (!in_queue(x, hdr, nhdr, d, n)) return false;
	uint64_t want = x->seq; bool queued = false; long end = ms() + WAIT_MS;
	if (x->streaming && !(queued = cap_queue(x, id, s))) return false;
	while (ms() < end) {
		struct pollfd f = {x->fd, POLLPRI | (queued ? POLLIN : 0), 0}; if (poll(&f, 1, 100) < 0 && errno != EINTR) return false;
		struct v4l2_event e;
		if (f.revents & POLLPRI) while (!xioctl(x->fd, VIDIOC_DQEVENT, &e)) if (e.type == V4L2_EVENT_SOURCE_CHANGE) {
			if (!cap_start(x, s) || !cap_queue(x, id, s)) return false;
			queued = true;
		}
		if (!queued) { if (f.revents & POLLERR) usleep(1000); continue; }
		struct v4l2_plane p[1] = {0}; struct v4l2_buffer b = {.type = CAP, .memory = V4L2_MEMORY_DMABUF, .length = 1, .m.planes = p};
		if (xioctl(x->fd, VIDIOC_DQBUF, &b)) { if (errno == EAGAIN) continue; if (errno == EPIPE) { usleep(1000); continue; } say("VIDIOC_DQBUF: %s", strerror(errno)); return false; }
		uint64_t ts = b.timestamp.tv_sec * 1000000ULL + b.timestamp.tv_usec;
		if (p[0].bytesused && ts == want) { if (b.flags & V4L2_BUF_FLAG_ERROR) say("picture %llu has errors", (unsigned long long)want); return true; }
		// for a hidden picture the chip first hands the surface back empty
		if (p[0].bytesused || !hidden) say("unexpected answer: picture %llu instead of %llu, %u bytes, flags %x", (unsigned long long)ts, (unsigned long long)want, p[0].bytesused, b.flags);
		if (!cap_queue(x, id, s)) return false;      // offer the surface again
	}
	say("no picture after %d ms", WAIT_MS); return false;
}

static unsigned bits(const uint8_t *d, size_t n, size_t *pos, int c) { unsigned v = 0; while (c--) { v = v << 1 | (*pos / 8 < n ? d[*pos / 8] >> (7 - *pos % 8) & 1 : 0); ++*pos; } return v; }

// which reference slots a hidden picture goes to, 0 for a visible one (profile 0)
static unsigned hidden_refs(const uint8_t *d, size_t n) {
	size_t p = 0; if (bits(d, n, &p, 2) != 2) return 0;
	unsigned prof = bits(d, n, &p, 1) | bits(d, n, &p, 1) << 1; if (prof == 3) p++;
	if (bits(d, n, &p, 1)) return 0;
	bool inter = bits(d, n, &p, 1), show = bits(d, n, &p, 1), res = bits(d, n, &p, 1);
	if (show) return 0;
	if (!inter) return 0xff;
	bool intra = bits(d, n, &p, 1); if (!res) p += 2;
	if (intra) p += 24;
	return bits(d, n, &p, 8);
}

// ---- H.264: write the two headers again ----------------------------------------

struct wr { uint8_t *d; size_t n, cap; unsigned cur; int k, zeros; bool ovf; };
static void wbyte(struct wr *w, uint8_t v) { if (w->n < w->cap) w->d[w->n++] = v; else w->ovf = true; }
static void wbit(struct wr *w, unsigned b) {
	w->cur = w->cur << 1 | (b & 1); if (++w->k < 8) return;
	if (w->zeros >= 2 && w->cur <= 3) { wbyte(w, 3); w->zeros = 0; }      // never looks like a start code
	w->zeros = w->cur ? 0 : w->zeros + 1; wbyte(w, w->cur); w->cur = 0; w->k = 0;
}
static void u(struct wr *w, int c, unsigned v) { while (c--) wbit(w, v >> c); }
static void ue(struct wr *w, unsigned v) { int c = 0; v++; while (v >> c > 1) c++; u(w, c, 0); u(w, c + 1, v); }
static void se(struct wr *w, int v) { ue(w, v > 0 ? 2 * v - 1 : -2 * v); }
static void nal(struct wr *w, int head) { wbyte(w, 0); wbyte(w, 0); wbyte(w, 0); wbyte(w, 1); wbyte(w, head); w->zeros = 0; }
static void nal_end(struct wr *w) { wbit(w, 1); while (w->k) wbit(w, 0); }

static const uint8_t zig4[16] = {0, 1, 4, 8, 5, 2, 3, 6, 9, 12, 13, 10, 7, 11, 14, 15};
static const uint8_t zig8[64] = {0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
	35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63};
static void scaling(struct wr *w, const uint8_t *l, const uint8_t *z, int n) {
	int last = 8; wbit(w, 1); for (int i = 0; i < n; i++) { int v = l[z[i]], e = v - last; if (e > 127) e -= 256; if (e < -128) e += 256; se(w, e); last = v; }
}
static unsigned level(unsigned mbs, unsigned refs) {
	static const struct { unsigned idc, frame, dpb; } l[] = {{31, 3600, 18000}, {40, 8192, 32768}, {42, 8704, 34816}, {50, 22080, 110400}, {51, 36864, 184320}};
	for (unsigned i = 0; i < 4; i++) if (mbs <= l[i].frame && mbs * (refs ? refs : 1) <= l[i].dpb) return l[i].idc;
	return 51;
}
static size_t h264_headers(const struct h264 *h, unsigned pps, uint8_t *out, size_t cap) {
	const VAPictureParameterBufferH264 *p = &h->pic; struct wr w = {.d = out, .cap = cap};
	unsigned mw = p->picture_width_in_mbs_minus1 + 1, mh = p->picture_height_in_mbs_minus1 + 1;
	nal(&w, 0x67); u(&w, 8, 100); u(&w, 8, 0); u(&w, 8, level(mw * mh, p->num_ref_frames)); ue(&w, 0);
	ue(&w, 1); ue(&w, 0); ue(&w, 0); u(&w, 1, 0); u(&w, 1, 0);      // 4:2:0, 8 bit
	ue(&w, p->seq_fields.bits.log2_max_frame_num_minus4); ue(&w, p->seq_fields.bits.pic_order_cnt_type);
	if (!p->seq_fields.bits.pic_order_cnt_type) ue(&w, p->seq_fields.bits.log2_max_pic_order_cnt_lsb_minus4);
	ue(&w, p->num_ref_frames); u(&w, 1, p->seq_fields.bits.gaps_in_frame_num_value_allowed_flag); ue(&w, mw - 1); ue(&w, mh - 1);
	u(&w, 1, 1); u(&w, 1, p->seq_fields.bits.direct_8x8_inference_flag); u(&w, 1, 0);      // whole frames, no cropping
	u(&w, 1, 1); u(&w, 8, 0); u(&w, 1, 1);      // extra information: only the limits on reordering
	u(&w, 1, 1); ue(&w, 0); ue(&w, 0); ue(&w, 16); ue(&w, 16); ue(&w, 0); ue(&w, p->num_ref_frames ? p->num_ref_frames : 1); nal_end(&w);
	nal(&w, 0x68); ue(&w, pps); ue(&w, 0); u(&w, 1, p->pic_fields.bits.entropy_coding_mode_flag); u(&w, 1, p->pic_fields.bits.pic_order_present_flag); ue(&w, 0);
	ue(&w, h->refs[pps][0]); ue(&w, h->refs[pps][1]); u(&w, 1, p->pic_fields.bits.weighted_pred_flag); u(&w, 2, p->pic_fields.bits.weighted_bipred_idc);
	se(&w, p->pic_init_qp_minus26); se(&w, p->pic_init_qs_minus26); se(&w, p->chroma_qp_index_offset);
	u(&w, 1, p->pic_fields.bits.deblocking_filter_control_present_flag); u(&w, 1, p->pic_fields.bits.constrained_intra_pred_flag); u(&w, 1, p->pic_fields.bits.redundant_pic_cnt_present_flag);
	u(&w, 1, p->pic_fields.bits.transform_8x8_mode_flag); u(&w, 1, h->has_iq);
	if (h->has_iq) {
		for (int i = 0; i < 6; i++) scaling(&w, h->iq.ScalingList4x4[i], zig4, 16);
		if (p->pic_fields.bits.transform_8x8_mode_flag) for (int i = 0; i < 2; i++) scaling(&w, h->iq.ScalingList8x8[i], zig8, 64);
	}
	se(&w, p->second_chroma_qp_index_offset); nal_end(&w); return w.ovf ? 0 : w.n;
}

static unsigned rue(const uint8_t *d, size_t n, size_t *p) { int z = 0; while (z < 31 && *p < n * 8 && !bits(d, n, p, 1)) z++; return (1u << z) - 1 + bits(d, n, p, z); }
// the PPS number of a slice, and the usual reference counts when the slice uses them
static int h264_slice(struct h264 *h, const VASliceParameterBufferH264 *sl, const uint8_t *nal, size_t len) {
	uint8_t d[96]; size_t n = 0, pos = 0; const VAPictureParameterBufferH264 *p = &h->pic;
	for (size_t i = 1, z = 0; i < len && n < sizeof d; i++) { if (z >= 2 && nal[i] == 3) { z = 0; continue; } z = nal[i] ? 0 : z + 1; d[n++] = nal[i]; }
	rue(d, n, &pos); unsigned type = rue(d, n, &pos) % 5, pps = rue(d, n, &pos); if (pps > 255) return -1;
	if (type == 2 || type == 4) return pps;
	bits(d, n, &pos, p->seq_fields.bits.log2_max_frame_num_minus4 + 4); if ((nal[0] & 31) == 5) rue(d, n, &pos);
	if (!p->seq_fields.bits.pic_order_cnt_type) { bits(d, n, &pos, p->seq_fields.bits.log2_max_pic_order_cnt_lsb_minus4 + 4); if (p->pic_fields.bits.pic_order_present_flag) rue(d, n, &pos); }
	if (p->pic_fields.bits.redundant_pic_cnt_present_flag) rue(d, n, &pos);
	if (type == 1) bits(d, n, &pos, 1);
	if (!bits(d, n, &pos, 1)) { h->refs[pps][0] = sl->num_ref_idx_l0_active_minus1 & 31; if (type == 1) h->refs[pps][1] = sl->num_ref_idx_l1_active_minus1 & 31; }
	return pps;
}

static bool bits_add(struct context *x, const void *d, size_t k) {
	if (x->nbits + k + 16 > x->abits) { size_t a = (x->nbits + k + 16) * 2; uint8_t *q = realloc(x->bits, a); if (!q) return false; x->bits = q; x->abits = a; }
	memcpy(x->bits + x->nbits, d, k); x->nbits += k; return true;
}
static VAStatus h264_buffer(struct context *x, struct buffer *b) {
	struct h264 *h = &x->h; size_t k = (size_t)b->size * b->num;
	if (b->type == VAPictureParameterBufferType && k >= sizeof h->pic) {
		memcpy(&h->pic, b->data, sizeof h->pic); h->has_pic = true;
		if (!h->pic.seq_fields.bits.frame_mbs_only_flag || h->pic.pic_fields.bits.field_pic_flag || h->pic.seq_fields.bits.chroma_format_idc != 1 ||
		    h->pic.bit_depth_luma_minus8 || h->pic.bit_depth_chroma_minus8 || h->pic.seq_fields.bits.pic_order_cnt_type == 1) { say("kind of H.264 the bridge does not do"); return VA_STATUS_ERROR_UNIMPLEMENTED; }
	} else if (b->type == VAIQMatrixBufferType && k >= sizeof h->iq) {
		memcpy(&h->iq, b->data, sizeof h->iq); h->has_iq = false;
		for (int i = 0; i < 96; i++) h->has_iq |= ((uint8_t *)h->iq.ScalingList4x4)[i] != 16;
		for (int i = 0; i < 128; i++) h->has_iq |= ((uint8_t *)h->iq.ScalingList8x8)[i] != 16;
	} else if (b->type == VASliceParameterBufferType && b->size >= sizeof *h->sl) {
		free(h->sl); h->sl = NULL; h->nsl = 0;
		if (!b->num) return VA_STATUS_SUCCESS;
		if (!(h->sl = calloc(b->num, sizeof *h->sl))) return VA_STATUS_ERROR_ALLOCATION_FAILED;
		for (h->nsl = 0; h->nsl < b->num; h->nsl++) memcpy(&h->sl[h->nsl], (uint8_t *)b->data + (size_t)b->size * h->nsl, sizeof *h->sl);
	} else if (b->type == VASliceDataBufferType) {
		if (!h->has_pic || !h->nsl) return VA_STATUS_ERROR_INVALID_BUFFER;
		for (unsigned i = 0; i < h->nsl; i++) {
			size_t o = h->sl[i].slice_data_offset, l = h->sl[i].slice_data_size; if (o > k || l > k - o || l < 2) return VA_STATUS_ERROR_INVALID_BUFFER;
			const uint8_t *d = (uint8_t *)b->data + o; int pps = h264_slice(h, &h->sl[i], d, l); if (pps < 0) return VA_STATUS_ERROR_INVALID_BUFFER;
			x->idr |= (d[0] & 31) == 5; x->pps = pps;
			if (!bits_add(x, "\0\0\0\1", 4) || !bits_add(x, d, l)) return VA_STATUS_ERROR_ALLOCATION_FAILED;
		}
		h->nsl = 0;
	}
	return VA_STATUS_SUCCESS;
}
// prepare headers to scatter-copy before slices when the chip does not have them yet
static bool h264_prepare(struct context *x, uint8_t *hdr, size_t *nhdr) {
	*nhdr = 0;
	size_t n = h264_headers(&x->h, x->pps, hdr, sizeof x->h.sent);
	if (!n) return false;
	if (!x->idr && n == x->h.nsent && !memcmp(hdr, x->h.sent, n)) return true;
	memcpy(x->h.sent, hdr, n); x->h.nsent = n; *nhdr = n; return true;
}

static VAStatus BeginPicture(VADriverContextP c, VAContextID id, VASurfaceID t) {
	struct context *x = get(D(c), CONTEXT, id); if (!x) return VA_STATUS_ERROR_INVALID_CONTEXT;
	if (!get(D(c), SURFACE, t)) return VA_STATUS_ERROR_INVALID_SURFACE;
	x->target = t; x->nbits = 0; x->idr = false; return VA_STATUS_SUCCESS;
}
static VAStatus RenderPicture(VADriverContextP c, VAContextID id, VABufferID *l, int n) {
	struct context *x = get(D(c), CONTEXT, id); if (!x) return VA_STATUS_ERROR_INVALID_CONTEXT;
	for (int i = 0; i < n; i++) {
		struct buffer *b = get(D(c), BUFFER, l[i]); if (!b) return VA_STATUS_ERROR_INVALID_BUFFER;
		if (x->h264) { VAStatus e = h264_buffer(x, b); if (e) { x->failed = true; return e; } }
		else if (b->type == VASliceDataBufferType && !bits_add(x, b->data, (size_t)b->size * b->num)) return VA_STATUS_ERROR_ALLOCATION_FAILED;
	}
	return VA_STATUS_SUCCESS;
}
static VAStatus EndPicture(VADriverContextP c, VAContextID id) {
	struct context *x = get(D(c), CONTEXT, id); if (!x) return VA_STATUS_ERROR_INVALID_CONTEXT;
	struct surface *s = get(D(c), SURFACE, x->target); if (!s) return VA_STATUS_ERROR_INVALID_SURFACE;
	if (x->failed || !x->nbits) return VA_STATUS_ERROR_DECODING_ERROR;
	uint8_t hdr[sizeof x->h.sent]; size_t nhdr = 0;
	if (x->h264 && !h264_prepare(x, hdr, &nhdr)) return VA_STATUS_ERROR_ALLOCATION_FAILED;
	unsigned refs = x->h264 ? 0 : hidden_refs(x->bits, x->nbits); size_t n = x->nbits;
	if (refs) {      // one unit: the hidden picture, "show slot k", and the list of the two sizes
		uint8_t *q = x->bits + n; uint32_t a = n; *q++ = 0x88 | __builtin_ctz(refs);
		*q++ = 0xc0 | 3 << 3 | 1; for (int v = 0; v < 2; v++) { uint32_t z = v ? 1 : a; for (int i = 0; i < 4; i++) *q++ = z >> 8 * i; }
		*q++ = 0xc0 | 3 << 3 | 1; n = q - x->bits;
	}
	if (decode(x, x->target, s, hdr, nhdr, x->bits, n, refs != 0)) return VA_STATUS_SUCCESS;
	say("giving up on this video"); x->failed = true; return VA_STATUS_ERROR_DECODING_ERROR;
}

static void context_free(struct context *x) {
	if (!x) return;
	for (int i = 0; i < x->nin; i++) munmap(x->in[i], x->inlen[i]);
	if (x->fd >= 0) { int t = OUT; ioctl(x->fd, VIDIOC_STREAMOFF, &t); t = CAP; if (x->streaming) ioctl(x->fd, VIDIOC_STREAMOFF, &t); close(x->fd); }
	free(x->h.sl); free(x->bits); free(x);
}
static VAStatus CreateContext(VADriverContextP c, VAConfigID g, int w, int h, int flag, VASurfaceID *l, int n, VAContextID *id) {
	struct config *k = get(D(c), CONFIG, g); if (!k) return VA_STATUS_ERROR_INVALID_CONFIG;
	struct context *x = calloc(1, sizeof *x); if (!x) return VA_STATUS_ERROR_ALLOCATION_FAILED;
	x->h264 = k->profile != VAProfileVP9Profile0; x->fd = open_decoder(D(c)->node); if (x->fd < 0) { say("no decoder: %s", strerror(errno)); goto bad; }
	struct v4l2_event_subscription es = {.type = V4L2_EVENT_SOURCE_CHANGE}; if (TRY(VIDIOC_SUBSCRIBE_EVENT, &es)) goto bad;
	if (x->h264 && !no_delay(x->fd)) { say("the driver cannot hand out pictures in decoding order"); goto bad; }
	struct v4l2_format f = {.type = OUT}; f.fmt.pix_mp.pixelformat = x->h264 ? V4L2_PIX_FMT_H264 : V4L2_PIX_FMT_VP9; f.fmt.pix_mp.width = w; f.fmt.pix_mp.height = h;
	f.fmt.pix_mp.num_planes = 1; f.fmt.pix_mp.plane_fmt[0].sizeimage = 2 << 20; if (TRY(VIDIOC_S_FMT, &f)) goto bad;
	struct v4l2_requestbuffers r = {.count = NIN, .type = OUT, .memory = V4L2_MEMORY_MMAP}; if (TRY(VIDIOC_REQBUFS, &r)) goto bad;
	for (unsigned i = 0; i < r.count && i < NIN; i++) {
		struct v4l2_plane p[1] = {0}; struct v4l2_buffer b = {.index = i, .type = OUT, .memory = V4L2_MEMORY_MMAP, .length = 1, .m.planes = p};
		if (TRY(VIDIOC_QUERYBUF, &b)) goto bad;
		void *m = mmap(NULL, p[0].length, PROT_READ | PROT_WRITE, MAP_SHARED, x->fd, p[0].m.mem_offset); if (m == MAP_FAILED) { say("mmap: %s", strerror(errno)); goto bad; }
		x->in[i] = m; x->inlen[i] = p[0].length; x->nin++;
	}
	int t = OUT; if (TRY(VIDIOC_STREAMON, &t)) goto bad;
	*id = add(D(c), CONTEXT, x);
	if (*id == VA_INVALID_ID) { context_free(x); return VA_STATUS_ERROR_ALLOCATION_FAILED; }
	say("new %s video %dx%d", x->h264 ? "H.264" : "VP9", w, h); return VA_STATUS_SUCCESS;
bad:	context_free(x); return VA_STATUS_ERROR_HW_BUSY;
}
static VAStatus DestroyContext(VADriverContextP c, VAContextID id) { struct context *x = take(D(c), CONTEXT, id); if (!x) return VA_STATUS_ERROR_INVALID_CONTEXT; say("video done, %llu pictures", (unsigned long long)x->seq); context_free(x); return VA_STATUS_SUCCESS; }

// ---- buffers and images ------------------------------------------------------

static VAStatus CreateBuffer(VADriverContextP c, VAContextID x, VABufferType t, unsigned size, unsigned num, void *data, VABufferID *id) {
	if (num && size > (64u << 20) / num) return VA_STATUS_ERROR_ALLOCATION_FAILED;
	struct buffer *b = calloc(1, sizeof *b); if (!b) return VA_STATUS_ERROR_ALLOCATION_FAILED;
	b->type = t; b->size = size; b->num = num; b->data = calloc(1, (size_t)size * num + 1); if (!b->data) { free(b); return VA_STATUS_ERROR_ALLOCATION_FAILED; }
	if (data) memcpy(b->data, data, (size_t)size * num);
	*id = add(D(c), BUFFER, b);
	if (*id == VA_INVALID_ID) { free(b->data); free(b); return VA_STATUS_ERROR_ALLOCATION_FAILED; }
	return VA_STATUS_SUCCESS;
}
static VAStatus BufferSetNumElements(VADriverContextP c, VABufferID id, unsigned n) {
	struct buffer *b = get(D(c), BUFFER, id); if (!b) return VA_STATUS_ERROR_INVALID_BUFFER; if (n > b->num) return VA_STATUS_ERROR_INVALID_PARAMETER; b->num = n; return VA_STATUS_SUCCESS;
}
static void sync_cpu(struct surface *s, uint64_t f) { struct dma_buf_sync y = {f | DMA_BUF_SYNC_RW}; xioctl(s->fd, DMA_BUF_IOCTL_SYNC, &y); }
static uint8_t *surface_map(struct surface *s) {
	if (!s->map) { void *m = mmap(NULL, s->size, PROT_READ | PROT_WRITE, MAP_SHARED, s->fd, 0); if (m != MAP_FAILED) s->map = m; }
	return s->map;
}
static VAStatus MapBuffer(VADriverContextP c, VABufferID id, void **p) {
	struct buffer *b = get(D(c), BUFFER, id); if (!b) return VA_STATUS_ERROR_INVALID_BUFFER;
	if (b->surf_id) {
		struct surface *s = get(D(c), SURFACE, b->surf_id); if (!s) return VA_STATUS_ERROR_INVALID_SURFACE;
		if (!(*p = surface_map(s))) return VA_STATUS_ERROR_OPERATION_FAILED;
		sync_cpu(s, DMA_BUF_SYNC_START);
	} else *p = b->data;
	return VA_STATUS_SUCCESS;
}
static VAStatus UnmapBuffer(VADriverContextP c, VABufferID id) {
	struct buffer *b = get(D(c), BUFFER, id); if (!b) return VA_STATUS_ERROR_INVALID_BUFFER;
	if (b->surf_id) { struct surface *s = get(D(c), SURFACE, b->surf_id); if (s) sync_cpu(s, DMA_BUF_SYNC_END); }
	return VA_STATUS_SUCCESS;
}
static VAStatus DestroyBuffer(VADriverContextP c, VABufferID id) { struct buffer *b = take(D(c), BUFFER, id); if (!b) return VA_STATUS_ERROR_INVALID_BUFFER; free(b->data); free(b); return VA_STATUS_SUCCESS; }

static const VAImageFormat nv12 = {.fourcc = VA_FOURCC_NV12, .byte_order = VA_LSB_FIRST, .bits_per_pixel = 12};
static VAStatus QueryImageFormats(VADriverContextP c, VAImageFormat *l, int *n) { l[0] = nv12; *n = 1; return VA_STATUS_SUCCESS; }
static VAStatus image_new(VADriverContextP c, int w, int h, int stride, int lines, size_t size, VASurfaceID sid, VAImage *o) {
	struct image *m = calloc(1, sizeof *m); struct buffer *b = calloc(1, sizeof *b); if (!m || !b) { free(m); free(b); return VA_STATUS_ERROR_ALLOCATION_FAILED; }
	b->type = VAImageBufferType; b->size = size; b->num = 1; b->surf_id = sid; if (!sid && !(b->data = calloc(1, size))) { free(m); free(b); return VA_STATUS_ERROR_ALLOCATION_FAILED; }
	m->va = (VAImage){.format = nv12, .width = w, .height = h, .data_size = size, .num_planes = 2, .pitches = {stride, stride}, .offsets = {0, stride * lines}};
	m->va.buf = add(D(c), BUFFER, b);
	if (m->va.buf == VA_INVALID_ID) { free(b->data); free(b); free(m); return VA_STATUS_ERROR_ALLOCATION_FAILED; }
	m->va.image_id = add(D(c), IMAGE, m);
	if (m->va.image_id == VA_INVALID_ID) { DestroyBuffer(c, m->va.buf); free(m); return VA_STATUS_ERROR_ALLOCATION_FAILED; }
	*o = m->va; return VA_STATUS_SUCCESS;
}
static VAStatus CreateImage(VADriverContextP c, VAImageFormat *f, int w, int h, VAImage *o) {
	if (f->fourcc != VA_FOURCC_NV12) return VA_STATUS_ERROR_INVALID_IMAGE_FORMAT;
	if (w <= 0 || h <= 0 || w > MAXW || h > MAXH) return VA_STATUS_ERROR_RESOLUTION_NOT_SUPPORTED;
	int st = ALIGN(w, 64), l = ALIGN(h, 2); return image_new(c, w, h, st, l, (size_t)st * l * 3 / 2, 0, o);
}
static VAStatus DeriveImage(VADriverContextP c, VASurfaceID id, VAImage *o) { struct surface *s = get(D(c), SURFACE, id); return s ? image_new(c, s->w, s->h, s->stride, s->lines, s->size, id, o) : VA_STATUS_ERROR_INVALID_SURFACE; }
static VAStatus DestroyImage(VADriverContextP c, VAImageID id) { struct image *m = take(D(c), IMAGE, id); if (!m) return VA_STATUS_ERROR_INVALID_IMAGE; DestroyBuffer(c, m->va.buf); free(m); return VA_STATUS_SUCCESS; }
static VAStatus copy(VADriverContextP c, VASurfaceID sid, VAImageID iid, bool put, int x, int y, unsigned w, unsigned h) {
	struct surface *s = get(D(c), SURFACE, sid); struct image *m = get(D(c), IMAGE, iid); if (!s) return VA_STATUS_ERROR_INVALID_SURFACE; if (!m) return VA_STATUS_ERROR_INVALID_IMAGE;
	struct buffer *b = get(D(c), BUFFER, m->va.buf); if (!b || b->surf_id || x || y || w > m->va.width || h > m->va.height || (int)w > s->w || (int)h > s->h) return VA_STATUS_ERROR_INVALID_PARAMETER;
	uint8_t *p = surface_map(s), *q = b->data; if (!p) return VA_STATUS_ERROR_OPERATION_FAILED;
	sync_cpu(s, DMA_BUF_SYNC_START);
	for (int pl = 0; pl < 2; pl++) for (unsigned r = 0; r < (pl ? (h + 1) / 2 : h); r++) {
		uint8_t *a = p + (pl ? s->stride * s->lines : 0) + (size_t)r * s->stride, *i = q + m->va.offsets[pl] + (size_t)r * m->va.pitches[pl]; unsigned k = pl ? ALIGN(w, 2) : w;
		if (put) memcpy(a, i, k); else memcpy(i, a, k);
	}
	sync_cpu(s, DMA_BUF_SYNC_END); return VA_STATUS_SUCCESS;
}
static VAStatus GetImage(VADriverContextP c, VASurfaceID s, int x, int y, unsigned w, unsigned h, VAImageID i) { return copy(c, s, i, false, x, y, w, h); }
static VAStatus PutImage(VADriverContextP c, VASurfaceID s, VAImageID i, int sx, int sy, unsigned sw, unsigned sh, int dx, int dy, unsigned dw, unsigned dh) { return sx || sy || sw != dw || sh != dh ? VA_STATUS_ERROR_INVALID_PARAMETER : copy(c, s, i, true, dx, dy, sw, sh); }

// ---- the rest of the interface: not offered ----------------------------------

#define NO { return VA_STATUS_ERROR_UNIMPLEMENTED; }
static VAStatus SetImagePalette(VADriverContextP c, VAImageID i, unsigned char *p) NO
static VAStatus QuerySubpictureFormats(VADriverContextP c, VAImageFormat *l, unsigned *f, unsigned *n) { *n = 0; return VA_STATUS_SUCCESS; }
static VAStatus CreateSubpicture(VADriverContextP c, VAImageID i, VASubpictureID *s) NO
static VAStatus DestroySubpicture(VADriverContextP c, VASubpictureID s) NO
static VAStatus SetSubpictureImage(VADriverContextP c, VASubpictureID s, VAImageID i) NO
static VAStatus SetSubpictureChromakey(VADriverContextP c, VASubpictureID s, unsigned a, unsigned b, unsigned m) NO
static VAStatus SetSubpictureGlobalAlpha(VADriverContextP c, VASubpictureID s, float a) NO
static VAStatus AssociateSubpicture(VADriverContextP c, VASubpictureID s, VASurfaceID *l, int n, short a, short b, unsigned short w, unsigned short h, short e, short f, unsigned short g, unsigned short i, unsigned fl) NO
static VAStatus DeassociateSubpicture(VADriverContextP c, VASubpictureID s, VASurfaceID *l, int n) NO
static VAStatus QueryDisplayAttributes(VADriverContextP c, VADisplayAttribute *l, int *n) { *n = 0; return VA_STATUS_SUCCESS; }
static VAStatus DisplayAttributes(VADriverContextP c, VADisplayAttribute *l, int n) NO
static VAStatus PutSurface(VADriverContextP c, VASurfaceID s, void *d, short a, short b, unsigned short w, unsigned short h, short e, short f, unsigned short g, unsigned short i, VARectangle *r, unsigned n, unsigned fl) NO

static VAStatus Terminate(VADriverContextP c) {
	struct driver *d = D(c); if (!d) return VA_STATUS_SUCCESS;
	for (unsigned i = 1; i < d->nobj; i++) { void *p = d->obj[i].p; switch (d->obj[i].kind) {
		case CONTEXT: context_free(p); break; case SURFACE: surface_free(p); break;
		case BUFFER: free(((struct buffer *)p)->data); /* fall through */ case CONFIG: case IMAGE: free(p); } }
	free(d->obj); pthread_mutex_destroy(&d->lock); free(d); c->pDriverData = NULL; return VA_STATUS_SUCCESS;
}

EXPORT VAStatus __vaDriverInit_1_0(VADriverContextP c) {
	char p[300]; debug = getenv("NEXUS_VA_DEBUG") != NULL; struct drm_state *ds = c->drm_state;
	if (!ds || ds->fd < 0) return VA_STATUS_ERROR_INVALID_DISPLAY;
	if (!find_node(p, sizeof p)) { say("the video chip is not there"); return VA_STATUS_ERROR_HW_BUSY; }
	struct driver *d = calloc(1, sizeof *d); if (!d) return VA_STATUS_ERROR_ALLOCATION_FAILED;
	d->drm = ds->fd; snprintf(d->node, sizeof d->node, "%s", p); pthread_mutex_init(&d->lock, NULL); c->pDriverData = d;
	c->version_major = VA_MAJOR_VERSION; c->version_minor = VA_MINOR_VERSION; c->str_vendor = "Nexus-OS video driver (iris)";
	c->max_profiles = NPROF; c->max_entrypoints = 1; c->max_attributes = 8; c->max_image_formats = 1; c->max_subpic_formats = 1; c->max_display_attributes = 1;
	struct VADriverVTable *v = c->vtable;
#define S(n) v->va##n = n
	S(Terminate); S(QueryConfigProfiles); S(QueryConfigEntrypoints); S(GetConfigAttributes); S(CreateConfig); S(DestroyConfig); S(QueryConfigAttributes);
	S(CreateSurfaces); S(CreateSurfaces2); S(DestroySurfaces); S(QuerySurfaceAttributes); S(SyncSurface); S(QuerySurfaceStatus); S(ExportSurfaceHandle); S(PutSurface);
	S(CreateContext); S(DestroyContext); S(BeginPicture); S(RenderPicture); S(EndPicture);
	S(CreateBuffer); S(BufferSetNumElements); S(MapBuffer); S(UnmapBuffer); S(DestroyBuffer);
	S(QueryImageFormats); S(CreateImage); S(DeriveImage); S(DestroyImage); S(GetImage); S(PutImage); S(SetImagePalette);
	S(QuerySubpictureFormats); S(CreateSubpicture); S(DestroySubpicture); S(SetSubpictureImage); S(SetSubpictureChromakey); S(SetSubpictureGlobalAlpha); S(AssociateSubpicture); S(DeassociateSubpicture);
	S(QueryDisplayAttributes); v->vaGetDisplayAttributes = DisplayAttributes; v->vaSetDisplayAttributes = DisplayAttributes;
	say("ready"); return VA_STATUS_SUCCESS;
}
