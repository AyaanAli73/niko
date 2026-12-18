"""Bounded, read-only browser DOM extraction script & Python parser (Part 8.2)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from jarvis_lite.config.schema import ScreenBrowserConfig
from jarvis_lite.vision.browser.bounds_validator import validate_viewport_bounds
from jarvis_lite.vision.browser.models import (
    BrowserControlRole,
    BrowserElementIdentity,
    BrowserElementObservation,
    SemanticLocatorDescriptor,
)
from jarvis_lite.vision.browser.sensitive_classifier import (
    classify_web_element_privacy,
    sanitize_web_text,
)
from jarvis_lite.vision.browser.url_sanitizer import sanitize_browser_url
from jarvis_lite.vision.models import PrivacyClassification

# Trusted, fixed, read-only DOM extraction function (zero DOM mutation, zero .value/storage reads).
BOUNDED_DOM_EXTRACT_JS = r"""
(opts) => {
  const maxDepth = Math.min(opts.max_dom_depth || 8, 12);
  const maxVisited = Math.min(opts.max_visited_nodes || 1500, 3000);
  const maxElements = Math.min(opts.max_elements || 100, 200);
  const maxHeadings = Math.min(opts.max_headings || 20, 50);
  const maxLinks = Math.min(opts.max_links || 30, 80);
  const maxTextChars = Math.min(opts.max_text_per_region || 300, 500);

  if (!window.__jarvisObsWeakMap) {
    window.__jarvisObsWeakMap = new WeakMap();
    window.__jarvisObsSeq = 0;
  }
  const wm = window.__jarvisObsWeakMap;
  const getToken = (el) => {
    let tok = wm.get(el);
    if (!tok) {
      window.__jarvisObsSeq += 1;
      tok = "node_" + window.__jarvisObsSeq;
      wm.set(el, tok);
    }
    return tok;
  };

  const vw = window.innerWidth || document.documentElement.clientWidth || 0;
  const vh = window.innerHeight || document.documentElement.clientHeight || 0;
  const trunc = [];
  const items = [];
  let visited = 0;
  let headings = 0;
  let links = 0;

  const LANDMARK_ROLES = new Set(["main", "navigation", "article", "dialog"]);
  const SENSITIVE_AC = new Set([
    "current-password", "new-password", "one-time-code",
    "cc-number", "cc-csc", "cc-exp", "cc-exp-month", "cc-exp-year", "cc-name"
  ]);

  const mapRole = (el, tag, itype, roleAttr) => {
    if (roleAttr) return roleAttr.toLowerCase();
    if (/^h[1-6]$/.test(tag)) return "heading";
    if (tag === "button" || (tag === "input" && (itype === "button" || itype === "submit" || itype === "reset"))) return "button";
    if (tag === "a" && el.hasAttribute("href")) return "link";
    if (tag === "input") {
      if (itype === "search") return "searchbox";
      if (itype === "checkbox") return "checkbox";
      if (itype === "radio") return "radio";
      return "textbox";
    }
    if (tag === "textarea") return "textbox";
    if (tag === "select") return "combobox";
    if (tag === "nav") return "navigation";
    if (tag === "main") return "main";
    if (tag === "article") return "article";
    if (tag === "dialog") return "dialog";
    if (tag === "li") return "listitem";
    return "";
  };

  const stack = [[document.body || document.documentElement, 0, "document"]];
  while (stack.length > 0) {
    if (visited >= maxVisited) { trunc.push("Visited node limit reached"); break; }
    if (items.length >= maxElements) { trunc.push("Retained element limit reached"); break; }

    const [el, depth, scope] = stack.shift();
    if (!el || el.nodeType !== 1) continue;
    visited += 1;

    const tag = (el.tagName || "").toLowerCase();
    if (tag === "script" || tag === "style" || tag === "noscript" || tag === "template") continue;

    const itype = (el.getAttribute("type") || "").toLowerCase();
    const roleAttr = (el.getAttribute("role") || "").toLowerCase();
    const role = mapRole(el, tag, itype, roleAttr);
    const ac = (el.getAttribute("autocomplete") || "").toLowerCase();
    const isEditable = el.isContentEditable === true;
    const domId = el.id || "";
    const testId = el.getAttribute("data-testid") || el.getAttribute("data-test-id") || "";
    const nameAttr = el.getAttribute("name") || "";

    const isSensitive = (
      itype === "password" || itype === "hidden" ||
      SENSITIVE_AC.has(ac) || isEditable || tag === "textarea"
    );

    let nextScope = scope;
    if (role === "dialog") nextScope = "dialog";
    else if (role === "navigation") nextScope = "navigation";
    else if (role === "main") nextScope = "main";

    if (role) {
      if (role === "heading" && headings >= maxHeadings) {
        if (!trunc.includes("Heading limit reached")) trunc.push("Heading limit reached");
      } else if (role === "link" && links >= maxLinks) {
        if (!trunc.includes("Link limit reached")) trunc.push("Link limit reached");
      } else {
        if (role === "heading") headings += 1;
        if (role === "link") links += 1;

        const rect = el.getBoundingClientRect();
        const style = window.getComputedStyle(el);
        const hiddenCss = (style.display === "none" || style.visibility === "hidden" || el.hasAttribute("hidden"));

        // Never read .value or sensitive labels
        let rawName = "";
        let nameSrc = "none";
        if (!isSensitive) {
          const aria = el.getAttribute("aria-label");
          if (aria) { rawName = aria; nameSrc = "aria-label"; }
          else if (tag !== "input" && !LANDMARK_ROLES.has(role) && el.innerText) { rawName = el.innerText; nameSrc = "text"; }
          else if (el.getAttribute("title")) { rawName = el.getAttribute("title"); nameSrc = "title"; }
        }
        if (rawName.length > maxTextChars) rawName = rawName.slice(0, maxTextChars);

        let hLevel = null;
        if (role === "heading") {
          const al = parseInt(el.getAttribute("aria-level") || "", 10);
          hLevel = Number.isFinite(al) ? al : ( /^h([1-6])$/.test(tag) ? parseInt(tag[1], 10) : 2 );
        }

        items.push({
          token: getToken(el),
          tag,
          input_type: itype,
          role,
          autocomplete: ac,
          is_contenteditable: isEditable,
          dom_id: domId,
          test_id: testId,
          name_attr: nameAttr,
          scope,
          raw_name: rawName,
          name_source: nameSrc,
          heading_level: hLevel,
          href: (!isSensitive && tag === "a") ? (el.getAttribute("href") || "") : "",
          disabled: el.disabled === true || el.getAttribute("aria-disabled") === "true",
          readonly: el.readOnly === true || el.getAttribute("aria-readonly") === "true",
          checked: (itype === "checkbox" || itype === "radio") ? Boolean(el.checked) : null,
          expanded: el.hasAttribute("aria-expanded") ? el.getAttribute("aria-expanded") === "true" : null,
          selected: el.hasAttribute("aria-selected") ? el.getAttribute("aria-selected") === "true" : null,
          hidden_css: hiddenCss,
          rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height }
        });
      }
    }

    if (!isSensitive && depth < maxDepth) {
      const children = el.children || [];
      for (let i = 0; i < children.length; i++) {
        stack.push([children[i], depth + 1, nextScope]);
      }
    } else if ((el.children || []).length > 0 && !trunc.includes("Max DOM depth reached")) {
      trunc.push("Max DOM depth reached");
    }
  }

  return {
    title: document.title || "",
    url: window.location.href || "",
    ready_state: document.readyState || "unknown",
    time_origin: String(performance.timeOrigin || 0),
    viewport_width: vw,
    viewport_height: vh,
    visited_nodes: visited,
    truncation_reasons: trunc,
    elements: items
  };
}
"""

_ROLE_MAP: dict[str, BrowserControlRole] = {
    "heading": BrowserControlRole.HEADING,
    "button": BrowserControlRole.BUTTON,
    "link": BrowserControlRole.LINK,
    "textbox": BrowserControlRole.TEXTBOX,
    "searchbox": BrowserControlRole.SEARCHBOX,
    "checkbox": BrowserControlRole.CHECKBOX,
    "radio": BrowserControlRole.RADIO,
    "combobox": BrowserControlRole.COMBOBOX,
    "tab": BrowserControlRole.TAB,
    "menuitem": BrowserControlRole.MENU_ITEM,
    "listitem": BrowserControlRole.LIST_ITEM,
    "article": BrowserControlRole.ARTICLE,
    "main": BrowserControlRole.MAIN_REGION,
    "navigation": BrowserControlRole.NAVIGATION_REGION,
    "dialog": BrowserControlRole.DIALOG,
}


def build_elements_from_raw(
    raw_payload: dict[str, Any],
    *,
    cfg: ScreenBrowserConfig,
    trusted_session_id: str,
    browser_session_id: str,
    page_id: str,
    nav_generation: int,
    document_identity: str,
    observation_id: str,
    expires_at: str,
) -> tuple[tuple[BrowserElementObservation, ...], int, tuple[str, ...]]:
    """Convert raw bounded DOM extraction into privacy-filtered BrowserElementObservations."""
    vw = int(raw_payload.get("viewport_width", 0) or 0)
    vh = int(raw_payload.get("viewport_height", 0) or 0)
    raw_list = list(raw_payload.get("elements") or [])
    trunc = list(raw_payload.get("truncation_reasons") or [])

    # Count (role, safe_name) occurrences to flag duplicate/ambiguous controls honestly
    pair_counts: dict[tuple[str, str], int] = {}
    pre_classified: list[tuple[dict[str, Any], PrivacyClassification, BrowserControlRole, str]] = []
    for item in raw_list:
        role_enum = _ROLE_MAP.get(str(item.get("role", "")).lower(), BrowserControlRole.UNKNOWN)
        priv = classify_web_element_privacy(
            tag_name=str(item.get("tag", "")),
            input_type=str(item.get("input_type", "")),
            role=str(item.get("role", "")),
            autocomplete=str(item.get("autocomplete", "")),
            is_contenteditable=bool(item.get("is_contenteditable", False)),
            dom_id=str(item.get("dom_id", "")),
            test_id=str(item.get("test_id", "")),
            name_attr=str(item.get("name_attr", "")),
        )
        safe_name = sanitize_web_text(
            str(item.get("raw_name", "")),
            privacy=priv,
            max_chars=cfg.max_text_per_region,
        )
        pre_classified.append((item, priv, role_enum, safe_name))
        if priv == PrivacyClassification.PUBLIC_CHROME and safe_name:
            k = (role_enum.value, safe_name.lower())
            pair_counts[k] = pair_counts.get(k, 0) + 1

    elements: list[BrowserElementObservation] = []
    redacted = 0
    total_text_chars = 0
    approx_bytes = 0
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    for idx, (item, priv, role_enum, safe_name) in enumerate(pre_classified, start=1):
        if priv in {PrivacyClassification.SENSITIVE_PASSWORD_OMITTED, PrivacyClassification.PROTECTED_BRANCH_OMITTED}:
            redacted += 1
        elif priv == PrivacyClassification.RESTRICTED_TEXT_REDACTED:
            redacted += 1

        if priv == PrivacyClassification.PUBLIC_CHROME:
            if total_text_chars + len(safe_name) > cfg.max_total_text_characters:
                if "Total text character budget reached" not in trunc:
                    trunc.append("Total text character budget reached")
                break
            total_text_chars += len(safe_name)

        test_id = str(item.get("test_id", "")) if priv != PrivacyClassification.SENSITIVE_PASSWORD_OMITTED else ""
        dom_id = str(item.get("dom_id", "")) if priv != PrivacyClassification.SENSITIVE_PASSWORD_OMITTED else ""
        safe_ident = test_id or dom_id

        bounds = validate_viewport_bounds(item.get("rect"), viewport_width=vw, viewport_height=vh)
        hidden_css = bool(item.get("hidden_css", False))
        if hidden_css:
            vis_assess = "hidden_css"
        elif bounds is None:
            vis_assess = "no_valid_bounds"
        elif bounds.intersects_viewport:
            vis_assess = "in_viewport_unverified_occlusion"
        else:
            vis_assess = "offscreen_outside_viewport"

        match_count = pair_counts.get((role_enum.value, safe_name.lower()), 1) if (priv == PrivacyClassification.PUBLIC_CHROME and safe_name) else 1
        ambiguous = match_count > 1 and not safe_ident
        loc_kind = "test_id" if test_id else ("dom_id" if dom_id else "role_name")

        safe_href = ""
        if item.get("href") and priv == PrivacyClassification.PUBLIC_CHROME:
            safe_href, _ = sanitize_browser_url(str(item.get("href")))

        ref_id = f"B{idx:03d}"
        el_obs = BrowserElementObservation(
            element_reference=ref_id,
            role=role_enum,
            safe_name=safe_name,
            name_source=str(item.get("name_source", "none")) if priv == PrivacyClassification.PUBLIC_CHROME else "redacted",
            safe_identifier=safe_ident,
            locator_descriptor=SemanticLocatorDescriptor(
                locator_kind=loc_kind,
                role=str(item.get("role", "")),
                safe_accessible_name=safe_name if priv == PrivacyClassification.PUBLIC_CHROME else "",
                exact_match=True,
                approved_test_id=test_id,
                approved_dom_id=dom_id,
                ancestor_scope=str(item.get("scope", "document")),
                frame_scope="main",
                ambiguous=ambiguous,
                match_count=match_count,
            ),
            frame_reference="main",
            viewport_bounds=bounds,
            visibility_assessment=vis_assess,
            enabled_state=(not bool(item.get("disabled", False))) if priv != PrivacyClassification.SENSITIVE_PASSWORD_OMITTED else None,
            readonly_state=bool(item.get("readonly", False)) if priv != PrivacyClassification.SENSITIVE_PASSWORD_OMITTED else None,
            checked_state=item.get("checked") if priv == PrivacyClassification.PUBLIC_CHROME else None,
            expanded_state=item.get("expanded") if priv == PrivacyClassification.PUBLIC_CHROME else None,
            selected_state=item.get("selected") if priv == PrivacyClassification.PUBLIC_CHROME else None,
            heading_level=item.get("heading_level"),
            safe_href=safe_href,
            privacy_classification=priv,
            reference_eligible=(priv != PrivacyClassification.SENSITIVE_PASSWORD_OMITTED),
            observed_at=now_iso,
            identity_evidence=BrowserElementIdentity(
                trusted_session_id=trusted_session_id,
                browser_session_id=browser_session_id,
                page_id=page_id,
                navigation_generation=nav_generation,
                document_identity=document_identity,
                observation_id=observation_id,
                dom_node_token=str(item.get("token", "")),
                role=role_enum.value,
                safe_name=safe_name,
                expires_at=expires_at,
            ),
        )
        el_bytes = len(json.dumps(el_obs.to_safe_dict(), ensure_ascii=False).encode("utf-8"))
        if approx_bytes + el_bytes > cfg.max_response_bytes:
            if "Response size budget reached" not in trunc:
                trunc.append("Response size budget reached")
            break
        approx_bytes += el_bytes
        elements.append(el_obs)

    return tuple(elements), redacted, tuple(trunc)


def compute_document_identity(raw_payload: dict[str, Any]) -> str:
    blob = json.dumps(
        {
            "url": raw_payload.get("url", ""),
            "time_origin": raw_payload.get("time_origin", ""),
        },
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]
