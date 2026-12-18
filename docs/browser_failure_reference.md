# Browser Failure Reference (Phase 03, Part 3.5)

## Classification Categories
`REQUEST_VALIDATION`, `PERMISSION`, `RESOURCE`, `DEPENDENCY`, `NETWORK`, `DNS`, `TRANSPORT`, `TLS`, `HTTP`, `BROWSER_LIFECYCLE`, `PAGE_LIFECYCLE`, `ACCESS_RESTRICTION`, `PAGE_LAYOUT`, `RESULT_SELECTION`, `MEDIA`, `TIMEOUT`, `CANCELLATION`, `VERIFICATION`, `INTERNAL_ERROR`, `UNKNOWN`.

## Precedence Order
1. Explicit cancellation (`CANCELLED`)
2. Request validation / permission / URL or redirect security policy (`PERMISSION_DENIED`, `BROWSER_BLOCKED_TARGET`, `BROWSER_REDIRECT_BLOCKED`)
3. Resource admission limits (`RESOURCE_INSUFFICIENT`, `TAB_LIMIT_REACHED`)
4. Missing Playwright / browser runtime (`BROWSER_PLAYWRIGHT_MISSING`, `BROWSER_NOT_FOUND`)
5. Browser session disconnection (`BROWSER_DISCONNECTED`)
6. Managed page closed or navigated (`PAGE_CLOSED`, `TAB_STATE_STALE`, `RESULT_STALE`)
7. TLS/certificate validation failures (`TLS_ERROR` — never bypassed/downgraded)
8. Website access gates (`LOGIN_REQUIRED`, `CONSENT_REQUIRED`, `CAPTCHA_OR_CHALLENGE`, `RATE_LIMITED`, `ACCESS_RESTRICTED`, `CONTENT_UNAVAILABLE`)
9. Network / DNS / Transport failures (`DNS_ERROR`, `CONNECTION_REFUSED`, `CONNECTION_RESET`, `PROXY_CONNECTION_FAILED`, `INTERNET_UNAVAILABLE_LIKELY`, `DESTINATION_UNREACHABLE`)
10. HTTP status errors (`HTTP_UNAUTHORIZED`, `HTTP_FORBIDDEN`, `HTTP_NOT_FOUND`, `HTTP_SERVER_ERROR`)
11. Operation deadlines (`TIMEOUT`)
12. Layout vs Empty vs Result errors (`DOM_LAYOUT_UNRECOGNIZED`, `EMPTY_RESULTS_CONFIRMED`, `NO_ELIGIBLE_RESULTS`, `RESULT_AMBIGUOUS`)
13. Media & verification failures (`VIDEO_PAGE_OPENED_PLAYBACK_PENDING`, `MEDIA_PROGRESS_NOT_VERIFIED`, `MEDIA_AD_PLAYING_WAIT`)

## Commands
- `.\.venv\Scripts\python.exe -m scripts.inspect_browser_failures --codes --categories --recovery-policies`
- `.\.venv\Scripts\python.exe -m scripts.inspect_network --status --policies --capabilities`
