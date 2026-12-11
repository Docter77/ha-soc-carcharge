# Release readiness

Beta 0.0.8b1 is released as an experimental GitHub pre-release with HACS layout, default observation, optional native outputs and graphical HA control. It is not installed on the development household; no physical charger acceptance is claimed.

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
- Duplicate SCC-writer checks, persistent command/restart-to-stop recovery and stop acknowledgement are isolated-tested. External-controller arbitration and hardware acceptance remain outstanding.
- Real charger/vehicle tests on a **separate** test installation, including phases and full cycles. The existing development go-e remains permanently excluded from control.

## Verification

Python unit/replay tests, disposable real-HA tests, JavaScript parity, synthetic whole-day weather/household simulations, browser tests, deterministic ZIP/import-closure checks and content screening. Synthetic tests do not establish forecast accuracy or prove a physical cycle.

CI only tests and builds artifacts. It does not publish releases or deploy to HA.

Reference: [HA integration manifest](https://developers.home-assistant.io/docs/creating_integration_manifest/) and [GitHub Python CI](https://docs.github.com/en/actions/tutorials/build-and-test-code/python).
