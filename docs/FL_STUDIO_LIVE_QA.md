# FL Studio live QA runbook

This runbook is opt-in and must use a disposable FL Studio project. It is not
part of ordinary CI. Do not use a project containing unreleased music,
third-party confidential material, or irreplaceable plugin state.

## Preconditions

- FL Studio is installed from Image-Line and activated under the user's own
  license.
- The user has reviewed Image-Line's current [Terms of Use](https://www.image-line.com/image-line-software-eula/).
- Python dependencies are installed from this repository.
- No Image-Line password, unlock key, factory content, FL Cloud content, or
  private audio is copied into the repository or test artifacts.

## First smoke test: Piano Roll create notes

1. Start FL Studio and create a new disposable project.
2. Create/select a target channel and open its Piano Roll.
3. Set the MCP server environment:

   ```text
   DAW_MCP_BACKEND=flstudio
   DAW_MCP_PROFILE=core,compose
   ```

4. Call `backend_status` and record its JSON response.
5. Call `prepare_flstudio_controller_script`, review that it is read-only,
   and install it with `install_flstudio_controller_script` using explicit
   approval into the FL Studio MIDI script folder:

   ```text
   Documents\\Image-Line\\FL Studio\\Settings\\Hardware\\DAW_AI
   ```

6. In FL Studio MIDI Settings, select the generated `DAW_AI FL Studio
   Controller (user)` script. Confirm the Script output shows `init ok` and
   the hint reports the FL Studio version. This is the read-only health check.
   Keep the controller folder path; it is the command directory for the opt-in
   smoke test below.
7. Call `prepare_flstudio_piano_roll_script` with a fresh operation id and a
   target identity such as `pattern:qa/channel:1`.
8. Review the returned command and script. Install it only through
   `install_flstudio_piano_roll_script` with explicit approval and the actual
   user Piano Roll scripts directory.
9. In FL Studio, run the installed script against the selected Piano Roll.
10. Confirm that the expected notes appear and that the dialog shows the target
   identity and operation id.
11. Save a new copy of the disposable project; do not overwrite the original.

## Evidence to record

Record only metadata, not project/audio contents:

- FL Studio version and edition;
- OS version;
- DAW_AI commit SHA and generated script version;
- target kind/identity;
- operation id;
- whether notes appeared exactly once;
- whether the original project stayed untouched;
- error text or screenshots if the script failed.

## Failure and stop conditions

- Stop if FL Studio asks for credentials from DAW_AI.
- Stop if the script targets a different Piano Roll than the user selected.
- Stop if a timeout is reported as success; classify it as `unknown`.
- Stop if a command would overwrite an existing script or project without a
  separate explicit approval.
- Do not expand to modify/delete notes, controller transport, mixer, plugins,
  render, or auto-save until this create-note test is repeatable on the target
  FL Studio version.

## Automated opt-in health smoke test

With FL Studio open and the user controller selected in MIDI Settings, run:

```powershell
$env:DAW_MCP_FL_LIVE = "1"
$env:DAW_MCP_FL_COMMAND_DIR = "C:\Users\<you>\Documents\Image-Line\FL Studio\Settings\Hardware\DAW_AI"
uv run --project . --extra dev pytest tests/test_live_flstudio.py -v -s
```

The test writes one uniquely named health command, waits up to
`DAW_MCP_FL_TIMEOUT` seconds (default 10), verifies the applied ack, and
removes only its own command/ack files. It does not open projects, add notes,
save, render, or mutate FL Studio state.
