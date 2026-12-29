"""Connectivity check: no credentials, no cookies, no audio, no VPN dependency."""
import urllib.request,urllib.error
def assess(opener=urllib.request.urlopen):
    try:
        req=urllib.request.Request('https://chatgpt.com/',method='HEAD',headers={'User-Agent':'DotVoice connectivity check'})
        with opener(req,timeout=4) as r:
            return 'reachable'
    except urllib.error.HTTPError as e:
        # A server HTTP response does not prove the real app works; Cloudflare
        # can reject HEAD even with a healthy connection. Let UI readiness decide.
        return 'http_response'
    except (OSError,ValueError):
        return 'unreachable'
