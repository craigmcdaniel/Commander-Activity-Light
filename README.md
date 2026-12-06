# Commander Activity Light

> "What is my purpose?"
>
> "You glow green."
>
> "Oh my God."
>
> "Keep complaining and I'll install a speaker."

A local, AI-client-independent physical activity indicator for Desktop Commander on Windows. It makes a Corsair RGB pump head breathe green when remote tool activity is detected, then hands lighting control back to iCUE.

## Why?

An MCP integration may not expose native tool lifecycle hooks to the client. Instead of modifying the client or Commander, this prototype observes existing call-log headers and newly spawned terminal processes. It does not measure CPU load or prove that an AI is reasoning.

```text
Desktop Commander -> log / process observation -> activity worker -> iCUE SDK -> LEDs
                                   supervisor -> heartbeat / recovery
```

## Behavior

- Active: smooth green breathing over three seconds, brightness 85–255.
- Idle: release SDK control after a 1.2-second tail; never paint the LEDs black.
- Observe at 250 ms intervals. A newly observed shell has a maximum 120-second activity lease to limit false positives from abandoned interactive terminals.
- A separate supervisor monitors a heartbeat (12-second timeout, 20-second startup allowance), restarts an exited worker, and uses a Windows job object for child cleanup.
- No network listener, additional AI inference, database, cooling changes, or saved-profile edits.

## Requirements and hardware scope

Windows, Python 3.12 x64, Desktop Commander, iCUE with SDK access enabled, and a compatible Corsair controller. The original setup uses an H150i ELITE CAPELLIX XT with Commander CORE, iCUE 5.52.93 and Python cuesdk 4.0.84.

**Hardware-specific prototype:** the worker requires a Commander CORE exposing exactly 69 LEDs and validates the first 21 LED IDs (720897–720917) and their coordinates before writing. A matching logical layout does not independently prove physical wiring. Verify the target zone yourself. Do not run the color test on an unverified layout.

## Install and try

From a PowerShell session in the clone, with iCUE running in the same interactive user session:

```powershell
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe .\probe_callback_lifetime.py
```

The probe is read-only. Enable the SDK client in iCUE if prompted; verify LED brightness, enumeration and mapping. The included `test_bright_amber.py` is an optional 15-second amber identification test, not the production green effect. Disconnect restores the existing profile under normal operation.

After verifying the hardware, and with no existing activity-light instance:

```powershell
.\install-task.ps1
```

The limited-privilege task starts at interactive logon. In Windows Task Scheduler, disable and end **Commander-Activity-Light** to stop it. Enable and run it to resume. Unregister only that task to uninstall it. Do not terminate Commander or iCUE.

## Observed footprint

On the original 32-logical-processor Windows host, during a six-second Commander operation:

| Component | Resident working set | Host CPU |
| --- | ---: | ---: |
| Worker | 12.15 MiB | 0.138% |
| Supervisor | 6.19 MiB | 0% measured |
| Total | 18.34 MiB | 0.138% |

Full local project, including the virtual environment and development probes, occupied about 15.1 MiB. These are short-sample observations, not a benchmark or an accounting of incremental iCUE overhead.

## Verification and limitations

See [validation notes](VALIDATION.md). Process activity and call headers are heuristics, not true request lifecycle hooks. Long non-shell calls, pre-existing interactive shells, package-layout changes, multiple Commander instances and process-ID reuse may produce missed or inaccurate signals. The supervisor uses the observed Commander package entry point or, if its command line is inaccessible, a unique same-session launch topology heuristic. It does not inspect or export command arguments. If discovery is ambiguous it waits.

Graceful idle release and physical green/off transitions were observed. A forced worker exit was followed by automatic replacement in under five seconds. Physical crash restoration, deliberate heartbeat-hang testing, reboot/logon and clean-install validation on other machines remain outstanding. This repository is a portable packaging of the working prototype, not a universal plug-and-play release.

## Future work

An explicit MCP lifecycle event filter could replace observation heuristics and expose start, completion, errors and correlation IDs to local subscribers. Hardware lighting is simply one possible subscriber.
