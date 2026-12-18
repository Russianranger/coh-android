# ConsolePort-style controller layer

The layer was staged here in PR 13 and is installed since 0.13.99: the app classes are
`android/interactive/src/main/java/io/github/russianranger/cohclientinteractive/Cp*.java`, the client
patches are `armport/patches/0139-armport-interact-nearest.patch` and
`0140-armport-controller-hud-state.patch`, and the tests are
`tools/android/interactive/test_consoleport_java.py`. The staged copies and the installer were removed
when it was installed; they are in the history at `8545a548b`.

What is left here is the approved mockup, which the drawing code is checked against:
`reference/consoleport_hud_mockup.dc.html` (live copy: https://claude.ai/artifact/C6DMxV48wzCrJRutzfHY7X).

The design, the defaults, the risks and what the integration changed:
[docs/consoleport_controller_handoff.md](../../docs/consoleport_controller_handoff.md).
