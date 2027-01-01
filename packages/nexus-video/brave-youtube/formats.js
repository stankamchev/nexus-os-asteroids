// The phone's video chip plays VP9 and H.264, not AV1. Sites that offer a choice pick one of those when AV1 is not on the list.
(() => {
  const av1 = t => /\bav01\b|\bav1\b/i.test(String(t));
  for (const C of [window.MediaSource, window.ManagedMediaSource]) if (C) { const f = C.isTypeSupported; C.isTypeSupported = function (t) { return !av1(t) && f.call(C, t); }; }
  const M = window.MediaCapabilities && MediaCapabilities.prototype;
  if (M) { const f = M.decodingInfo; M.decodingInfo = function (c) { return c?.type === 'media-source' && av1(c?.video?.contentType) ? Promise.resolve({supported: false, smooth: false, powerEfficient: false, configuration: c}) : f.call(this, c); }; }
})();
