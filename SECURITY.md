# Security policy

SOE handles local creator media and may store OAuth credentials and tokens on the user's computer. Treat these files as sensitive.

## Reporting a vulnerability

Please do not publish exploitable details in a public issue. Use GitHub's **Report a vulnerability** flow on this repository when private vulnerability reporting is available. If it is not enabled, contact the repository maintainer privately through GitHub before sharing technical details.

Include the affected version or commit, impact, reproduction steps, and a safe proof of concept. Do not attach real OAuth tokens, client secrets, private videos, or personal data.

## Supported versions

Security fixes are developed against the latest code on the `main` branch. Older packaged builds may not receive backports.

## Local data safety

Do not commit or share `review_data/`, `youtube_client_secret.json`, YouTube OAuth tokens, private source media, or generated clips. Public Twitch clip discovery does not require Twitch credentials. Rotate any credential that is accidentally exposed.
