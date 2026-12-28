# The local Logic Apps runtime works on the Mac and on Linux

Decided 2026-12-27, for [the flow](../flow.md) that hands in e-mails.

**Question.** Does a small workflow with only built-in steps run in the local Logic Apps runtime without an Azure account, on a Mac and on Linux?

**Answer.** Yes, on both. The local workflow therefore runs on Linux in a job of its own, `flow`, and the test program that would replace the runtime is not needed.

## What ran

[`trials/logic-apps/run.sh`](../../trials/logic-apps/run.sh) downloads the tools into one work folder, starts them, sends two simulated e-mails and stops everything. It ran on macOS 27.2 on ARM and on Ubuntu 24.04 on x86-64, with the same workflow file and the same answers:

| E-mail | Path in the workflow | Answer |
| --- | --- | --- |
| With an attachment | Request, condition, HTTP call to a stand-in for the core, response | 202, with the stand-in's reply |
| Without an attachment | Request, condition, response | 200, "no attachment", and the stand-in was not called |

The workflow is [`deliver-email/workflow.json`](../../trials/logic-apps/deliver-email/workflow.json). It is stateful, so the runtime keeps its state in Microsoft's storage emulator, Azurite.

No Azure account, sign-in or key was used. The script gives the programs only the settings it lists and a home folder inside the work folder.

## What the `flow` job needs

- **Azure Functions Core Tools 4.17.0, the workflow extension bundle 1.200.12, Azurite 3.38.0 and Node.js 26.15.1.** [`install.sh`](../../trials/logic-apps/install.sh) holds the SHA-256 sums for Core Tools, the bundle and Node.js. `package-lock.json` holds the sums for Azurite and its packages. A .NET installation is not needed.
- **`FUNCTIONS_WORKER_RUNTIME=node`.** With `dotnet`, Core Tools stopped and asked for the .NET SDK, on both machines. On the Mac, the separate .NET 8 host in the package did not start either, because macOS stops that unsigned file.
- **A version range for the bundle in `host.json`.** With `[1.200.12]`, `func start --offline` did not find the unpacked bundle on the Mac. With `[1.200.12, 1.200.13)` it did, on both machines.
- **The storage account name `devstoreaccount1`.** With another name in Azurite, a run with a file of 100 kB never finished, and the log said "FastCloudStorageBlobClient only supports single target with SAS or token". With this name, a file of 10 MB went through.
- **Free ports on 127.0.0.1.** The script uses 10000, 10001, 10002, 17071 and 17080, and stops if one is taken. The integration tests let the system pick them.

## Telemetry and network

Core Tools and Azurite have settings that turn telemetry off, and the script uses them. The host still kept a connection to Microsoft's Application Insights service. The script therefore points `HTTPS_PROXY` at a closed port on 127.0.0.1. After that, `lsof` showed connections to 127.0.0.1 only, on both machines. The script looks once, after both e-mails are answered, and fails if it sees any other address.

`--address 127.0.0.1` keeps the host off the network. Azurite and the stand-in also listen on 127.0.0.1 only.

## What the licences allow

This is a reading of the licence texts, not legal advice.

| Tool | Licence | What it means here |
| --- | --- | --- |
| Core Tools, Azurite | MIT | Free to use and share, with the licence text |
| Workflow extension bundle | Microsoft Logic Apps Runtime SDK, `LICENSE.txt` in the bundle | "internal design, test and evaluation purposes". No sharing or publishing of the software, no use for "commercial, non-profit, or revenue-generating activities", and no benchmark results to others without Microsoft's approval |

Section 3a of the bundle's licence says that the software "may collect information about you and your use of the software, and send that to Microsoft". It says that you may opt out of "many of these scenarios, but not all".

Nothing from Microsoft is in this repository. Everyone who runs the script downloads the tools from Microsoft, npm and nodejs.org and accepts the terms themselves. No image with the runtime inside is built or published, and this page gives no timings.

## Not tested

- The Outlook steps and the custom connector in Power Automate. They need an account.
- A runtime that stops in the middle of a run.
- Other processors than the two above.

[The flow](../flow.md) says what the finished workflow has been tested with.
