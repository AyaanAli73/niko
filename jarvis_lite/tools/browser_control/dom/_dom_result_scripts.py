"""Immutable internal DOM landmark & search-result extraction scripts (no arbitrary JS tool)."""

from __future__ import annotations

_INSPECT_PAGE_LANDMARKS_SCRIPT = """
() => {
  const path = (window.location && window.location.pathname ? window.location.pathname : '/').toLowerCase();
  const host = (window.location && window.location.hostname ? window.location.hostname : '').toLowerCase();
  const stateAttr = (document.documentElement && document.documentElement.getAttribute('data-jarvis-page-state')) ||
                    (document.body && document.body.getAttribute('data-jarvis-page-state')) || '';
  const hasPasswordForm = Boolean(document.querySelector('form input[type="password"], [data-jarvis-login-form="true"]'));
  const requiresAuthLandmark = Boolean(
    stateAttr === 'login_required' ||
    document.querySelector('[data-jarvis-auth-required="true"], form[action*="signin"], form[action*="login"]')
  );
  const hasConsentDialog = Boolean(
    stateAttr === 'consent_required' ||
    document.querySelector('[data-jarvis-consent-dialog="true"], #consent-dialog, form[action*="consent"]')
  );
  const hasCaptchaWidget = Boolean(
    stateAttr === 'captcha_or_challenge' ||
    document.querySelector('[data-jarvis-captcha="true"], #captcha-challenge, .g-recaptcha, iframe[src*="recaptcha"]')
  );
  const blockedContentLandmark = Boolean(
    stateAttr === 'access_forbidden' ||
    document.querySelector('[data-jarvis-blocked-content="true"]')
  );
  const contentUnavailableLandmark = Boolean(
    stateAttr === 'content_unavailable' ||
    document.querySelector('[data-jarvis-content-unavailable="true"]')
  );
  const emptyResultsConfirmed = Boolean(
    stateAttr === 'empty_results' ||
    document.querySelector('[data-jarvis-empty-results="true"], #empty-results-marker')
  );
  const layoutUnrecognized = Boolean(
    stateAttr === 'unsupported_layout' ||
    document.querySelector('[data-jarvis-unsupported-layout="true"]')
  );
  const hasVideoPlayer = Boolean(document.querySelector('video, .html5-video-player'));
  const isSearchPage = Boolean(
    path === '/search' || path === '/results' ||
    document.querySelector('#search-results, #contents, [data-jarvis-search-layout]')
  );
  const hasSecInterstitial = Boolean(host.startsWith('chrome-error') || document.querySelector('#main-frame-error, .interstitial-wrapper'));

  return {
    state_attr: stateAttr || null,
    has_password_form: hasPasswordForm,
    requires_auth_landmark: requiresAuthLandmark,
    has_consent_dialog: hasConsentDialog,
    has_captcha_widget: hasCaptchaWidget,
    blocked_content_landmark: blockedContentLandmark,
    content_unavailable_landmark: contentUnavailableLandmark,
    empty_results_confirmed: emptyResultsConfirmed,
    layout_unrecognized: layoutUnrecognized,
    has_video_player: hasVideoPlayer,
    is_search_results_page: isSearchPage,
    has_security_interstitial: hasSecInterstitial,
  };
}
"""

_EXTRACT_DOM_RESULTS_SCRIPT = """
() => {
  const normText = (s) => (s || '').replace(/\\s+/g, ' ').trim();
  const isElemVisible = (el) => {
    if (!el) return false;
    const style = window.getComputedStyle ? window.getComputedStyle(el) : null;
    if (style && (style.display === 'none' || style.visibility === 'hidden' || Number(style.opacity || '1') === 0)) {
      return false;
    }
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };

  // Recognize supported primary or changed layouts ONLY (never fall back to arbitrary document.querySelectorAll('a'))
  const layoutSelectors = [
    { name: 'primary_youtube_or_fixture', container: 'ytd-video-renderer, [data-jarvis-result="true"], .search-result-item' },
    { name: 'changed_layout_cards', container: 'article[data-result-kind], section.feed-card[data-kind], [data-layout-v2-card]' },
    { name: 'google_search_blocks', container: '#search div.g, div[data-sokoban-container]' },
  ];

  let matchedStrategy = null;
  let containers = [];
  for (const strat of layoutSelectors) {
    const found = Array.from(document.querySelectorAll(strat.container));
    if (found.length > 0) {
      matchedStrategy = strat.name;
      containers = found;
      break;
    }
  }

  const out = [];
  for (let i = 0; i < containers.length; i++) {
    const card = containers[i];
    if (card.closest('nav, header, footer')) continue;
    const visible = isElemVisible(card);
    const link = card.matches('a[href]') ? card : (card.querySelector('a[data-result-link="true"], h3 a[href], a#video-title[href], a[href]'));
    if (!link) continue;
    const rawHref = link.getAttribute('href') || '';
    let absUrl = '';
    try {
      absUrl = new URL(rawHref, window.location.href).href;
    } catch (_) {
      continue;
    }
    const sponsoredAttr = card.getAttribute('data-sponsored') || card.getAttribute('data-ad') || link.getAttribute('data-sponsored') || '';
    const badgeEl = card.querySelector('.sponsored-badge, [data-badge="ad"], ytd-ad-slot-renderer');
    const badgeText = badgeEl ? normText(badgeEl.textContent).toLowerCase() : '';
    const isSponsored = Boolean(
      sponsoredAttr === 'true' ||
      card.classList.contains('sponsored') ||
      card.classList.contains('ad-result') ||
      badgeText === 'sponsored' ||
      badgeText === 'ad'
    );
    const kindAttr = (card.getAttribute('data-result-kind') || card.getAttribute('data-kind') || '').toLowerCase();
    const isVideoHref = absUrl.includes('/watch') || absUrl.includes('/media_player.html') || absUrl.includes('youtu.be/');
    let kind = 'web';
    if (kindAttr === 'channel' || absUrl.includes('/channel/') || absUrl.includes('/@')) {
      kind = 'channel';
    } else if (kindAttr === 'nav' || card.getAttribute('data-nav-chrome') === 'true') {
      kind = 'nav_chrome';
    } else if (kindAttr === 'video' || isVideoHref || card.tagName.toLowerCase() === 'ytd-video-renderer') {
      kind = 'video';
    }
    const title = normText(link.getAttribute('title') || link.textContent || card.getAttribute('aria-label') || '');
    out.push({
      raw_index: i,
      title: title.slice(0, 200),
      url: absUrl,
      is_sponsored: isSponsored,
      is_visible: visible && isElemVisible(link),
      kind: kind,
      selector_strategy: matchedStrategy,
    });
  }

  return {
    page_url: String(window.location ? window.location.href : ''),
    page_title: String(document.title || ''),
    layout_matched: matchedStrategy !== null,
    selector_strategy: matchedStrategy,
    candidates: out,
  };
}
"""
