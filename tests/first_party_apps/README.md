# Test apps of the screen's own places

First party apps for the browser tests of slots (protocol 1.4: `[panel] slot`; frontend/compositor's
e2e/platform-slots.spec.ts): first party only as a test makes one -- this folder named by `LIGHTHOUSE_FIRST_PARTY_APPS`
and found through `LIGHTHOUSE_APPS_PATH` (the "platform" platform of frontend/compositor/playwright.config.ts) -- never
shipped (apps/ holds Lighthouse's own). One app a slot: Veil (`overlay`), Nook (`corner`), Launch (`new_tab`) -- the
`side` slot is the list's column, the Sidebar's (Lighthouse's own, apps/sidebar), here as on any platform -- each a panel
alone that says which it is, Nook as tall as it asks; and Dock, a panel of the work area taking what is dropped on it.
