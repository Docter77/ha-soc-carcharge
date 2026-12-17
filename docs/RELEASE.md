# Release readiness

Beta 0.0.8b15 is an experimental pre-release with default live observation, saved preferences, optional native outputs, site-qualified vehicle selection and robust storage readback. A supervised installation has reached real three-phase charging. This is partial hardware evidence; a complete independent charging/phase acceptance cycle and HACS update acceptance remain open.

## Before public preview

- MIT license and copyright notice selected; included in both artifacts.
- Public repository, manifest documentation/issue URLs and codeowner are configured.
- HACS metadata and bundled dashboard are prepared. Validate the public repository with HACS/hassfest, test a real custom-repository download/update, and complete branding before requesting catalog inclusion. Local packaging tests alone do not prove HACS approval.
- Run CI on that repository and test the exact packaged ZIP in a clean, separate HA configuration.
- Check setup, input errors, dashboard, unloading/removal and diagnostic privacy.
- Clearly distinguish default observation from explicitly enabled real control and the isolated laboratory.

## Before real charging control

- Universal target generator with documented energy/forecast assumptions.
- Verified plant adapters for battery discharge ceilings and household limits.
- Duplicate SCC-writer checks, persistent command/restart-to-stop recovery and stop acknowledgement are isolated-tested. An explicit previous-controller interlock is available; complete external-controller and hardware acceptance remain outstanding.
- Real charger/vehicle tests on a **separate** test installation, including phases and full cycles. Never use a production configuration for automated tests; real commissioning requires explicit user authorization and site supervision.

## Verification

Python unit/replay tests, disposable real-HA tests, JavaScript parity, synthetic whole-day weather/household simulations, browser tests, deterministic ZIP/import-closure checks and content screening. Synthetic tests do not establish forecast accuracy or prove a physical cycle.

CI only tests and builds artifacts. It does not publish releases or deploy to HA.

Reference: [HA integration manifest](https://developers.home-assistant.io/docs/creating_integration_manifest/) and [GitHub Python CI](https://docs.github.com/en/actions/tutorials/build-and-test-code/python).

### House battery target and PV thresholds

In curve mode with an external target, choose **Auto** to follow the configured source or **Fix** to use the stored setpoint. Existing installations retain Auto. The fixed value can be saved in advance. It must exceed the reserve by at least five percentage points. The active source and setpoint survive reloads. Changing the source does not start a stopped session. Both modes use the same SOC curves and offset. A missing automatic target never silently selects Fix.

**Fast** drives current adjustment. **Slow** is compared with **PV On** and **PV Off** for start, hold and stop decisions. All four values are in watts. The public demo uses a synthetic automatic target of 60%.
