# Trial: a workflow in the local Logic Apps runtime

Run it with an empty work folder. It downloads about 1 GB there and installs nothing outside it. The folder grows to over 3 GB.

```
./run.sh "$(mktemp -d)"
```

You need `bash`, `curl`, `python3`, `lsof`, `shasum` and `tar`, on macOS on ARM or Linux on x86-64. By running it you accept Microsoft's terms for the workflow runtime. [The result](../../docs/decisions/logic-apps.md) says what they allow.

The last line is `result: the workflow ran and gave both expected answers`. Delete the work folder afterwards.
