# Norvak QA v1.1

This pilot runs on pull requests to main, pushes to main and manual dispatch. It does not deploy, write to repositories or merge changes.

Run from the repository root with Python 3.10+ and Node.js available:

    python3 -m unittest discover -s tools -p 'test_norvak_qa.py' -v
    python3 tools/norvak_qa.py

The checker validates local HTML/CSS resource references, anchors, duplicate IDs, social preview images, srcset, quoted CSS imports, inline style URLs, required pages, configured bilingual slogans, deprecated Norvak Links URLs and syntax of site JavaScript (.js/.mjs/.cjs). It exits nonzero on findings. The tests use temporary fixtures; no live pages are altered.

For another static site, adapt tools/norvak-qa.json (host, project prefix, required pages, branding and legacy URLs). Keep historical projects out of this rollout. External and cross-project links are counted but not fetched; audit them separately to avoid transient network failures blocking unrelated PRs. This is a static checker, not a complete HTML/CSS parser or browser test: dynamic references, inline JavaScript, complex CSS escapes, runtime behavior, visual QA, accessibility, external availability and duplicate assets require separate checks. All discovered .js/.mjs/.cjs files outside excluded dependency and hidden directories are checked.

For the Norvak production site, the optional `seo` profile also verifies each canonical URL, Open Graph URL, shared social image, Twitter card type, sitemap membership and robots sitemap location against norvakweb.com. External crawler behavior and live previews still require separate verification.

A passing run is necessary for review, not automatic approval. Required branch protection is a separate configuration decision. Chepo approves merges.

## Project-specific QA profiles

- `tools/profiles/respiro-y-renuevo.json`: exact template paths are evaluated relative to the root where the layout generator inserts them; generated pages are still checked normally. The templates are not excluded.
- `tools/profiles/my-day-by-chepo.json`: the four routes implemented in app.mjs are explicitly listed for index.html. Other missing fragments remain errors. Browser verification is still required; the configuration itself does not prove routing works.

To check a separate checkout, run `python3 tools/norvak_qa.py --root /path/to/site --config tools/profiles/respiro-y-renuevo.json` (or the My Day profile). These profiles are not deployment changes.

## Browser QA (Playwright)

The separate Chromium job exercises the exact checked-out commit using a loopback-only static server. It does not deploy or contact customers. Run locally in VS Code or a terminal:

    cd tools/browser-qa
    npm install
    npx playwright install chromium
    npm test

The dev-only dependency is pinned. The public site still has no runtime dependencies or build step. The suite covers 5 pages × 8 viewport widths × 2 languages × 3 themes (240 configurations), plus 18 functional and targeted contrast scenarios for navigation, language/theme persistence, portfolio filters, contact composition and validation, no-JavaScript fallback branded cover motion, and light-mode badge/contact-label contrast at mobile and desktop widths, plus founder artwork tag contrast and caption clearance in all three themes at three widths. The targeted contrast checks require at least 4.5:1 on the specified opaque backgrounds. The no-JavaScript test verifies native fieldset state, every control's effective disabled state, and that FormData contains no entries. The matrix checks document overflow, heading bounds, page errors and selected page invariants. Failure screenshots and traces are collected in the GitHub Actions artifact; the HTML report can also be opened with npm run test:report.

External HTTP requests are blocked in the ordinary tests; no real inquiry is sent. This is not a pixel-diff baseline, full accessibility audit, live-link check, performance benchmark, or physical-device/Safari verification. Set NORVAK_QA_URL to an approved preview origin to run the same suite against a deployment. A failed test is a finding, not permission to relax the assertion or merge.
