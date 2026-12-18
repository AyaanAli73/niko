"""Deterministic multilingual parser for Part 3.4 browser media, tab, and history commands."""

from __future__ import annotations

import re

from jarvis_lite.commands.models import ParsedCommand

_DRY_SUFFIX_RE = re.compile(r"^(.+?)\s+(--dry-run)$", re.IGNORECASE)

_MEDIA_PLAY_RE = re.compile(
    r"^(?:(?:play|start)\s+(?:browser\s+|active\s+)?video|video\s+(?:play\s+karo|chalao|शुरू\s+करो)|वीडियो\s+चलाओ)$",
    re.IGNORECASE,
)
_MEDIA_PAUSE_RE = re.compile(
    r"^(?:pause\s+(?:the\s+)?(?:browser\s+)?video|video\s+(?:pause\s+karo|roko|बंद\s+करो|रोको)|वीडियो\s+रोको)$",
    re.IGNORECASE,
)
_MEDIA_RESUME_RE = re.compile(
    r"^(?:resume\s+(?:the\s+)?(?:browser\s+)?video|video\s+(?:resume\s+karo|chalu\s+karo))$",
    re.IGNORECASE,
)
_MEDIA_TOGGLE_RE = re.compile(
    r"^(?:toggle\s+(?:video\s+playback|browser\s+media)|video\s+toggle\s+karo)$",
    re.IGNORECASE,
)
_MEDIA_STATUS_RE = re.compile(
    r"^(?:video\s+status|browser\s+media\s+status|media\s+player\s+status|video\s+kya\s+chal\s+raha\s+hai)$",
    re.IGNORECASE,
)
_MEDIA_FS_ENTER_RE = re.compile(
    r"^(?:enter\s+fullscreen|fullscreen\s+(?:the\s+)?video|video\s+fullscreen\s+karo|fullscreen\s+karo)$",
    re.IGNORECASE,
)
_MEDIA_FS_EXIT_RE = re.compile(
    r"^(?:exit\s+fullscreen|leave\s+fullscreen|fullscreen\s+band\s+karo|fullscreen\s+se\s+bahar\s+aao)$",
    re.IGNORECASE,
)
_MEDIA_VOL_RE = re.compile(
    r"^(?:set\s+)?(?:browser\s+|video\s+|player\s+)(?:video\s+)?volume\s+(?:to\s+)?(-?\d+)\s*%?(?:\s+karo)?$",
    re.IGNORECASE,
)
_MEDIA_MUTE_RE = re.compile(
    r"^(?:mute\s+(?:the\s+)?(?:browser\s+)?video|mute\s+browser\s+media|video\s+mute\s+karo|video\s+ki\s+awaaz\s+band\s+karo)$",
    re.IGNORECASE,
)
_MEDIA_UNMUTE_RE = re.compile(
    r"^(?:unmute\s+(?:the\s+)?(?:browser\s+)?video|unmute\s+browser\s+media|video\s+unmute\s+karo|video\s+ki\s+awaaz\s+chalu\s+karo)$",
    re.IGNORECASE,
)
_MEDIA_SEEK_REL_RE = re.compile(
    r"^(?:(?:forward|skip\s+forward)\s+video\s+(-?\d+(?:\.\d+)?)\s*(?:s|sec|secs|second|seconds)?|"
    r"(?:rewind|seek\s+(?:video\s+)?back)\s+(?:video\s+)?(-?\d+(?:\.\d+)?)\s*(?:s|sec|secs|second|seconds)?|"
    r"video\s+(\d+(?:\.\d+)?)\s*(?:s|sec|second|seconds)\s+(aage|peeche)\s+karo)$",
    re.IGNORECASE,
)
_MEDIA_SEEK_TO_RE = re.compile(
    r"^(?:seek\s+video\s+to\s+(-?\d+(?:\.\d+)?)\s*(?:s|sec|secs|second|seconds)?|"
    r"video\s+(-?\d+(?:\.\d+)?)\s*(?:s|sec|second|seconds)\s+par\s+le\s+jao)$",
    re.IGNORECASE,
)
_MEDIA_SPEED_RE = re.compile(
    r"^(?:(?:set\s+)?(?:video|playback)\s+speed\s+(?:to\s+)?(-?\d+(?:\.\d+)?)\s*x?)$",
    re.IGNORECASE,
)

_TAB_LIST_RE = re.compile(
    r"^(?:list\s+(?:browser\s+)?tabs|show\s+(?:browser\s+)?tabs|browser\s+tabs|khule\s+tabs\s+dikhao|kitne\s+tabs\s+khule\s+hain)$",
    re.IGNORECASE,
)
_TAB_NEW_TARGET_RE = re.compile(
    r"^(?:open\s+(.+?)\s+in\s+(?:a\s+)?new\s+tab|(.+?)\s+naye\s+tab\s+mein\s+kholo)$",
    re.IGNORECASE,
)
_TAB_NEW_PLAIN_RE = re.compile(
    r"^(?:(?:open\s+)?new\s+(?:browser\s+)?tab(?:\s+(.+))?|naya\s+tab\s+kholo)$",
    re.IGNORECASE,
)
_TAB_NEXT_RE = re.compile(
    r"^(?:(?:switch\s+to\s+|select\s+)?next\s+(?:browser\s+)?tab|agla\s+tab(?:\s+(?:kholo|par\s+jao))?)$",
    re.IGNORECASE,
)
_TAB_PREV_RE = re.compile(
    r"^(?:(?:switch\s+to\s+|select\s+)?previous\s+(?:browser\s+)?tab|pichla\s+tab(?:\s+(?:kholo|par\s+jao))?)$",
    re.IGNORECASE,
)
_TAB_SELECT_RE = re.compile(
    r"^(?:(?:select|switch\s+to)\s+tab\s+(.+)|tab\s+(.+?)\s+(?:kholo|par\s+jao)|(.+?)\s+wale\s+tab\s+par\s+jao)$",
    re.IGNORECASE,
)
_TAB_CONFIRM_CLOSE_RE = re.compile(
    r"^(?:confirm\s+tab\s+close(?:\s+(.+))?|tab\s+close\s+confirm\s+karo)$",
    re.IGNORECASE,
)
_TAB_CLOSE_RE = re.compile(
    r"^(?:close\s+(?:(?:the\s+)?(?:current|active)\s+tab|tab(?:\s+(.+))?)|(?:current\s+)?tab\s+band\s+karo)$",
    re.IGNORECASE,
)
_HIST_BACK_RE = re.compile(
    r"^(?:browser\s+back|go\s+back(?:\s+in\s+browser)?|back\s+in\s+browser|browser\s+mein\s+peeche\s+jao|pichle\s+page\s+par\s+jao)$",
    re.IGNORECASE,
)
_HIST_FWD_RE = re.compile(
    r"^(?:browser\s+forward|go\s+forward(?:\s+in\s+browser)?|forward\s+in\s+browser|browser\s+mein\s+aage\s+jao|agle\s+page\s+par\s+jao)$",
    re.IGNORECASE,
)
_HIST_RELOAD_RE = re.compile(
    r"^(?:reload\s+(?:the\s+)?(?:page|tab|browser)|refresh\s+(?:the\s+)?(?:page|tab|browser)|page\s+reload\s+karo)$",
    re.IGNORECASE,
)

# Part 3.5 Network, Failure, Recovery & Part 3.3 Video Result Selection
_NET_STATUS_RE = re.compile(
    r"^(?:network\s+status|internet\s+status|internet\s+chal\s+raha\s+hai\s+kya|network\s+status\s+batao|"
    r"इंटरनेट\s+की\s+स्थिति\s+बताओ|नेटवर्क\s+चेक\s+करो|connection\s+check\s+karo)$",
    re.IGNORECASE,
)
_NET_DIAGNOSE_RE = re.compile(
    r"^(?:diagnose\s+(google|youtube)(?:\s+connection)?|(google|youtube)\s+connection\s+check\s+karo)$",
    re.IGNORECASE,
)
_FAIL_STATUS_RE = re.compile(
    r"^(?:last\s+browser\s+error(?:\s+batao)?|पिछली\s+ब्राउज़र\s+त्रुटि\s+बताओ|"
    r"(?:youtube|google)\s+kyun\s+nahi\s+khul\s+raha)$",
    re.IGNORECASE,
)
_REC_STATUS_RE = re.compile(
    r"^(?:check\s+browser\s+recovery\s+status|browser\s+recovery\s+status)$",
    re.IGNORECASE,
)
_REC_REINSPECT_RE = re.compile(
    r"^(?:recheck\s+current\s+page|check\s+current\s+page|browser\s+state\s+dobara\s+check\s+karo|"
    r"page\s+dobara\s+check\s+karo|browser\s+continue\s+karo|पेज\s+दोबारा\s+चेक\s+करो)$",
    re.IGNORECASE,
)
_REC_CLEAR_RE = re.compile(
    r"^(?:clear\s+browser\s+recovery\s+context|clear\s+failure\s+history)$",
    re.IGNORECASE,
)
_REC_RESTART_CONFIRM_RE = re.compile(
    r"^(?:confirm\s+browser\s+restart|browser\s+restart\s+confirm\s+karo)$",
    re.IGNORECASE,
)
_REC_RESTART_RE = re.compile(
    r"^(?:restart\s+automation\s+browser|automation\s+browser\s+restart\s+karo)$",
    re.IGNORECASE,
)
_INSPECT_RESULTS_RE = re.compile(
    r"^(?:inspect\s+search\s+results|refresh\s+search\s+results|search\s+results\s+dikhao)$",
    re.IGNORECASE,
)
_OPEN_VIDEO_RES_RE = re.compile(
    r"^(?:open\s+video\s+result(?:\s+(\d+|first|second|third|1st|2nd|3rd))?)$",
    re.IGNORECASE,
)
_PLAY_VIDEO_RES_RE = re.compile(
    r"^(?:play\s+(?:video\s+)?result(?:\s+(\d+|first|second|third|1st|2nd|3rd))?|"
    r"(first|second|third|1st|2nd|3rd|pehla|dusra)\s+video\s+play\s+karo)$",
    re.IGNORECASE,
)


def parse_browser_media_or_tab_command(raw_text: str, normalized_text: str) -> ParsedCommand | None:
    """Match unambiguous EN/HI/Hinglish browser media, tab, and history commands."""
    body = normalized_text.strip()
    flags: tuple[str, ...] = ()
    dry_m = _DRY_SUFFIX_RE.match(body)
    if dry_m:
        body = dry_m.group(1).strip()
        flags = ("--dry-run",)

    def _pc(phrase: str, *args: str) -> ParsedCommand:
        return ParsedCommand(
            raw_text=raw_text,
            normalized_text=normalized_text,
            matched_phrase=phrase,
            positional_args=tuple(args),
            flags=flags,
        )

    # 1. Browser Media Controls
    if _MEDIA_PLAY_RE.match(body):
        return _pc("play video")
    if _MEDIA_PAUSE_RE.match(body):
        return _pc("pause video")
    if _MEDIA_RESUME_RE.match(body):
        return _pc("resume video")
    if _MEDIA_TOGGLE_RE.match(body):
        return _pc("toggle video")
    if _MEDIA_STATUS_RE.match(body):
        return _pc("video status")
    if _MEDIA_FS_ENTER_RE.match(body):
        return _pc("enter fullscreen")
    if _MEDIA_FS_EXIT_RE.match(body):
        return _pc("exit fullscreen")
    if _MEDIA_MUTE_RE.match(body):
        return _pc("mute video")
    if _MEDIA_UNMUTE_RE.match(body):
        return _pc("unmute video")

    m_vol = _MEDIA_VOL_RE.match(body)
    if m_vol:
        return _pc("set video volume", m_vol.group(1))

    m_srel = _MEDIA_SEEK_REL_RE.match(body)
    if m_srel:
        if m_srel.group(1) is not None:
            return _pc("seek video", m_srel.group(1))
        if m_srel.group(2) is not None:
            val = m_srel.group(2)
            signed = val if val.startswith("-") else f"-{val}"
            return _pc("seek video", signed)
        amt = m_srel.group(3)
        direction = (m_srel.group(4) or "").lower()
        return _pc("seek video", f"-{amt}" if direction == "peeche" else amt)

    m_sto = _MEDIA_SEEK_TO_RE.match(body)
    if m_sto:
        pos = m_sto.group(1) if m_sto.group(1) is not None else m_sto.group(2)
        return _pc("seek video to", str(pos))

    m_spd = _MEDIA_SPEED_RE.match(body)
    if m_spd:
        return _pc("set video speed", m_spd.group(1))

    # 2. Browser Tabs & Navigation History
    if _TAB_LIST_RE.match(body):
        return _pc("list tabs")

    m_nt = _TAB_NEW_TARGET_RE.match(body)
    if m_nt:
        tgt = (m_nt.group(1) or m_nt.group(2) or "").strip()
        return _pc("new tab", tgt) if tgt else _pc("new tab")

    m_np = _TAB_NEW_PLAIN_RE.match(body)
    if m_np:
        tgt = (m_np.group(1) or "").strip()
        return _pc("new tab", tgt) if tgt else _pc("new tab")

    if _TAB_NEXT_RE.match(body):
        return _pc("next tab")
    if _TAB_PREV_RE.match(body):
        return _pc("previous tab")

    m_sel = _TAB_SELECT_RE.match(body)
    if m_sel:
        sel_arg = (m_sel.group(1) or m_sel.group(2) or m_sel.group(3) or "").strip()
        if sel_arg:
            return _pc("select tab", sel_arg)

    m_cc = _TAB_CONFIRM_CLOSE_RE.match(body)
    if m_cc:
        tgt = (m_cc.group(1) or "").strip()
        return _pc("confirm tab close", tgt) if tgt else _pc("confirm tab close")

    m_tc = _TAB_CLOSE_RE.match(body)
    if m_tc:
        tgt = (m_tc.group(1) or "").strip()
        return _pc("close tab", tgt) if tgt else _pc("close tab")

    if _HIST_BACK_RE.match(body):
        return _pc("browser back")
    if _HIST_FWD_RE.match(body):
        return _pc("browser forward")
    if _HIST_RELOAD_RE.match(body):
        return _pc("reload page")

    # 3. Network Diagnostics, Failure Recovery & DOM Result Playback (Parts 3.3 prereq & 3.5)
    if _NET_STATUS_RE.match(body):
        return _pc("network status")
    m_nd = _NET_DIAGNOSE_RE.match(body)
    if m_nd:
        prov = (m_nd.group(1) or m_nd.group(2) or "google").lower()
        return _pc("diagnose connection", prov)
    if _FAIL_STATUS_RE.match(body):
        return _pc("last browser error")
    if _REC_STATUS_RE.match(body):
        return _pc("browser recovery status")
    if _REC_REINSPECT_RE.match(body):
        return _pc("recheck current page")
    if _REC_CLEAR_RE.match(body):
        return _pc("clear browser recovery")
    if _REC_RESTART_CONFIRM_RE.match(body):
        return _pc("confirm browser restart")
    if _REC_RESTART_RE.match(body):
        return _pc("restart automation browser")
    if _INSPECT_RESULTS_RE.match(body):
        return _pc("inspect search results")
    m_ov = _OPEN_VIDEO_RES_RE.match(body)
    if m_ov:
        arg = m_ov.group(1) or "1"
        return _pc("open video result", arg)
    m_pv = _PLAY_VIDEO_RES_RE.match(body)
    if m_pv:
        arg = m_pv.group(1) or m_pv.group(2) or "1"
        return _pc("play video result", arg)

    return None
