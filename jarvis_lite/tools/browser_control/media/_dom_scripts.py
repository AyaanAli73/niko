"""Immutable internal DOM inspection and media control scripts (no user JS execution)."""

from __future__ import annotations

_INSPECT_MEDIA_SCRIPT = """
() => {
  const safeNum = (v) => (typeof v === 'number' && Number.isFinite(v) ? Number(v.toFixed(4)) : null);
  const safeHost = (raw) => {
    if (!raw || typeof raw !== 'string') return null;
    try {
      const u = new URL(raw, window.location.href);
      return u.hostname ? u.hostname.toLowerCase() : null;
    } catch (_) {
      return null;
    }
  };

  const fsEl = document.fullscreenElement || null;
  const ytPlayer = document.querySelector('.html5-video-player');
  const ytAdShowing = Boolean(
    ytPlayer && (ytPlayer.classList.contains('ad-showing') || ytPlayer.classList.contains('ad-interrupting'))
  );
  const mediaEls = Array.from(document.querySelectorAll('video, audio'));
  const elements = mediaEls.map((el, idx) => {
    const tag = (el.tagName || '').toLowerCase();
    const rect = el.getBoundingClientRect();
    const style = window.getComputedStyle ? window.getComputedStyle(el) : null;
    const styleVisible = !style || (style.display !== 'none' && style.visibility !== 'hidden' && Number(style.opacity || '1') > 0);
    const hasBox = rect.width > 0 && rect.height > 0;
    const inYt = Boolean(el.closest('.html5-video-player'));
    const inAdContainer = Boolean(
      el.closest('.ytp-ad-showing, .ad-showing, [data-ad-player="true"], [aria-hidden="true"]')
    );
    const visible = tag === 'audio' ? styleVisible : (styleVisible && hasBox);
    const fsActive = Boolean(
      fsEl && (fsEl === el || fsEl.contains(el) || (inYt && ytPlayer && (fsEl === ytPlayer || fsEl.contains(ytPlayer))))
    );
    const elError = el.error ? { code: el.error.code || 0, message: String(el.error.message || 'media_error') } : null;
    const controlsAttr = Boolean(el.hasAttribute('controls'));
    return {
      index: idx,
      tag_name: tag,
      in_youtube_player: inYt,
      in_ad_container: inAdContainer || (inYt && ytAdShowing),
      visible: visible,
      has_box: hasBox,
      controls_visible: controlsAttr,
      width: Math.round(rect.width),
      height: Math.round(rect.height),
      area: Math.round(rect.width * rect.height),
      paused: Boolean(el.paused),
      ended: Boolean(el.ended),
      seeking: Boolean(el.seeking),
      ready_state: Number(el.readyState || 0),
      network_state: Number(el.networkState || 0),
      current_time_seconds: safeNum(el.currentTime) ?? 0.0,
      duration_seconds: safeNum(el.duration),
      playback_rate: safeNum(el.playbackRate) ?? 1.0,
      volume_percent: Math.round((typeof el.volume === 'number' && Number.isFinite(el.volume) ? el.volume : 1.0) * 100),
      muted: Boolean(el.muted),
      fullscreen: fsActive,
      src_host: safeHost(el.currentSrc || el.getAttribute('src') || ''),
      has_source: Boolean(el.currentSrc || el.getAttribute('src') || el.querySelector('source')),
      title: (el.getAttribute('aria-label') || el.getAttribute('title') || '').trim().slice(0, 160) || null,
      error: elError ? elError.message : null,
    };
  });

  const host = (window.location && window.location.hostname ? window.location.hostname : '').toLowerCase();
  const isYtHost = host === 'youtube.com' || host.endsWith('.youtube.com') || host === 'youtu.be';
  const ytTitleEl = document.querySelector('h1.ytd-watch-metadata yt-formatted-string, h1.title');
  const ytTitle = ytTitleEl && ytTitleEl.textContent ? ytTitleEl.textContent.trim().slice(0, 160) : null;

  return {
    page_url: String(window.location ? window.location.href : ''),
    page_title: String(document.title || ''),
    url_host: host || null,
    is_youtube_watch: Boolean(isYtHost && (window.location.pathname || '').startsWith('/watch') && ytPlayer),
    ad_playing: ytAdShowing,
    fullscreen_active: fsEl !== null,
    focused: Boolean(document.hasFocus ? document.hasFocus() : false),
    player_title: ytTitle,
    elements: elements,
  };
}
"""

_EXECUTE_MEDIA_ACTION_SCRIPT = """
async ({ index, action, value }) => {
  const els = Array.from(document.querySelectorAll('video, audio'));
  const el = els[index];
  if (!el && action !== 'exit_fullscreen') {
    return { executed: false, error_name: 'MEDIA_PLAYER_NOT_FOUND', error_message: 'Target media element missing.' };
  }
  try {
    if (action === 'play') {
      const p = el.play();
      if (p && typeof p.then === 'function') {
        await p;
      }
      return { executed: true, error_name: null, error_message: null };
    }
    if (action === 'pause') {
      el.pause();
      return { executed: true, error_name: null, error_message: null };
    }
    if (action === 'set_volume') {
      const pct = Math.max(0, Math.min(100, Number(value)));
      el.volume = pct / 100.0;
      return { executed: true, error_name: null, error_message: null };
    }
    if (action === 'mute') {
      el.muted = true;
      return { executed: true, error_name: null, error_message: null };
    }
    if (action === 'unmute') {
      el.muted = false;
      return { executed: true, error_name: null, error_message: null };
    }
    if (action === 'seek_to') {
      el.currentTime = Number(value);
      return { executed: true, error_name: null, error_message: null };
    }
    if (action === 'set_speed') {
      el.playbackRate = Number(value);
      return { executed: true, error_name: null, error_message: null };
    }
    if (action === 'enter_fullscreen') {
      const container = el.closest('.html5-video-player') || el;
      if (document.fullscreenElement === container || document.fullscreenElement === el) {
        return { executed: true, error_name: null, error_message: null };
      }
      if (typeof container.requestFullscreen === 'function') {
        await container.requestFullscreen();
        return { executed: Boolean(document.fullscreenElement), error_name: null, error_message: null };
      }
      return { executed: false, error_name: 'MEDIA_FULLSCREEN_UNAVAILABLE', error_message: 'Fullscreen API unavailable.' };
    }
    if (action === 'exit_fullscreen') {
      if (!document.fullscreenElement) {
        return { executed: true, error_name: null, error_message: null };
      }
      if (typeof document.exitFullscreen === 'function') {
        await document.exitFullscreen();
        return { executed: !document.fullscreenElement, error_name: null, error_message: null };
      }
      return { executed: false, error_name: 'MEDIA_FULLSCREEN_UNAVAILABLE', error_message: 'exitFullscreen unavailable.' };
    }
    return { executed: false, error_name: 'INVALID_ARGUMENT', error_message: 'Unsupported internal media action.' };
  } catch (err) {
    return {
      executed: false,
      error_name: err && err.name ? String(err.name) : 'MediaActionError',
      error_message: err && err.message ? String(err.message).slice(0, 240) : String(err),
    };
  }
}
"""
