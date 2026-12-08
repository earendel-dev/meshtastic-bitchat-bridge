# Changelog

## Alpha 0.000 security and stability refresh

- Require a visible, applied radio card and a complete route before enabling Start. Require explicit selection of public BLE chat and display the exact restored destinations and sources with check marks.

- Recheck the private route immediately before BLE writes and clear stale address-to-identity state on disconnect.
- Keep retained queues bounded across route switches, recover stalled discovery and keep the interface responsive during normal shutdown.
- Track Tor Start, Check and Stop independently, and close the SOCKS connection after a failed or cancelled health check.
- Update the signed Tor Expert Bundle to 16.0.3.
- Keep the optional source tag consistent in both forwarding directions and add `[bridge]` to new desktop messages when it fits.
- Count the actual Meshtastic acknowledgement for private PKI messages.
- Show the published SHA-256 for a rebuild with the same version and finish deferred shutdown when a release response cannot be parsed.

## 0.0.0-preview.27 — Alpha 1 — 2026-11-29

- Update the Internet diagram with one remote Meshtastic node and its phone client.
- Move language and theme into Settings and add category-specific desktop notifications.
- Apply the sender-nickname preference to desktop-composed messages and count the transmitted UTF-8 bytes.
- Filter the bounded journal and export anonymous, versioned JSON alongside the existing TXT export.
- Check compatible GitHub releases on demand and on ordinary exit, with SHA-256 verification for manual updates.
- Complete Stop after a failed radio start and honor disabled restart recovery.

## 0.0.0-preview.22 — 2026-11-25

- Fix startup after selecting PRIMARY 0 or another channel from a previously cached radio list; keep displayed and internal route selections synchronized.
- Use one mode-aware requirements predicate for header status, Start availability and startup validation. Report separate missing conditions and actual startup failures.
- Preserve forum and recipient identities across list refreshes and contact selection, and correct private-card roster geometry.
- Expose authenticated duplicate-contact reasons and explicit confirmed recovery in Briar, preserving cancellation and unrelated contacts, notes, forums and account identity.
- Standardize product, window, tray and PE metadata names. Keep stable EXE filenames and preserve legacy storage and protocol identifiers.
- Separate UI translations from program logic; enforce English source, history and publication metadata in CI and release preparation.
- Add PRIMARY 0, contact recovery, language-boundary and native three-account stabilization regressions.

This is a stabilization release. Physical acceptance and remaining deployment limits are reported separately from automated checks.
