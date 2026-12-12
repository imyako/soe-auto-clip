# Streamer-reaction editing choices

This changes how captions render **after** SOE already accepts a creator reaction.
It does not make unrelated game audio or a visible facecam alone eligible, change
clip timing, or add publishing.

| Source | What SOE used |
| --- | --- |
| [Twitch portrait clip workflow](https://blog.twitch.tv/en/2024/08/28/creating-and-sharing-clips-for-mobile-just-got-easier/) | Keep vertical framing/layout distinct from the source recording; leave the verified facecam and gameplay composition intact. |
| [YouTube Shorts editor: visual guides and timeline](https://support.google.com/youtube/answer/16215842) | Leave room for the right-side feed controls and bottom overlays; drive text from the clip’s timeline. Player controls vary; these pixel margins are SOE’s choices, not a platform guarantee. |
| [OpenShorts subtitle implementation](https://github.com/mutonby/openshorts/blob/8779f2e6dd15e7ded49e63a41e964977025a3cd8/subtitles.py) | One short line with a width budget and one grouped timing source for burned captions and sidecars. SOE uses its own width estimate and does not copy code or bundle fonts from this project. |
| [PeakSnip rendering](https://github.com/ahmadtahir1399/peaksnip/blob/f0a5f81b96fe93fad073bd55515bd5d32a357f82/studio/render.py) | Keep words readable and timed to speech. SOE uses steady positions and a moving amber emphasis rather than adopting the upstream animation/code. |

The user’s two YouTube reference URLs (gvY-Bd2OMc0 and HmIPVeEceHc) could
not be opened during this research. No claims are made about their contents,
and their media was not downloaded.

SOE uses bounded one-line phrases, one non-overlapping cue timeline, and
high-contrast active word emphasis without moving the line. Generated text is
biased away from the right-side controls with 100px left, 200px right, and
360px bottom margins at 1080×1920. Already-captioned sources bypass the new
burned-in effect so SOE does not stack duplicate subtitles; the plain SRT
sidecar remains available. Real clips should still be previewed on the target
platform before publishing.
