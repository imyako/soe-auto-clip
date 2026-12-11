# SOE brand assets

SOE uses a dark graphite base with metallic silver typography and restrained violet energy accents. The brand language is motion, editing, signal, and a clean finished result.

## Asset guide

- \`assets/soe-mark.svg\` is the square static mark used by the desktop app and generated Windows/macOS app icons.
- \`assets/soe-wordmark.svg\` is the scalable static horizontal wordmark for documentation and other surfaces.
- \`assets/soe-logo-animation.gif\` is the animated logo reveal used in the GitHub README.
- \`assets/soe-workflow-animation.gif\` illustrates the real product pipeline: public-source discovery, Rust Core indexing/probing/scoring, AI-assisted editing, then review and publishing.

GitHub displays GIF animation in Markdown. SVG remains the crisp vector format for static marks; GitHub does not animate SVG content inline. Keep the app icon static so it stays sharp at small operating-system sizes.

## Rebuild the workflow animation

From the repository root:

\`\`\`bash
python scripts/build_github_showcase.py
\`\`\`

The generated GIF is intentionally short and compact for repository visitors and for users cloning the source.
