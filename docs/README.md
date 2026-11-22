# Documentation

Read them in this order:

1. [`design.md`](design.md) (also as a formatted PDF:
   [`design.pdf`](design.pdf), made by `make pdf`): the design document. What eSim needs, the
   architecture and every module, how checking, installing, updating and
   configuring work together, and the evaluation.
2. [`verification.md`](verification.md): every requirement of the task, the
   command that checks it, and the result.
3. [`decisions.md`](decisions.md): each design decision (D1-D23) with its reason.
4. [`doctor-gaps.md`](doctor-gaps.md): the cases eSim's own doctor misses, which
   the evaluation compares against.
5. [`windows-notes.md`](windows-notes.md): eSim 2.6's Windows layout, with
   citations, and the Windows CI history.
6. [`json-schema.md`](json-schema.md): the `--json` output of every command.
7. [`check-changes.md`](check-changes.md): every change to the checks after they
   were frozen for the evaluation, and whether Gate 7 was rerun.
8. [`environment.md`](environment.md): the machine and the package versions the
   tests and the manifest's tested ranges were recorded with.

[`demo/`](demo/) holds real command output: the README's command examples
(`demo/commands/`, made by `eval/readme_examples.sh`), fresh-clone transcripts,
status and doctor on the reference machines, a read-only run on Windows 11, and
KiCad screenshots.

Development notes (walkthroughs of each part, the video script) are in
[`../dev-notes/`](../dev-notes/); they are not part of the submitted documentation.
