# Working on rtlsim

Keep chip behaviour here and firmware expectations in the sibling
`rtlpg-tests` suite. Reproduce a model change with a small program or a
control-mode test. Check [the architecture](DESIGN.md) against current
`src/` and [supported options](README.md#options). Keep CPU integration
in `src/shim/` and `src/cpu/`. Leave `third_party/` and generated files alone.

## Part of the shared development system

This repository, `RTLPlayground` and `rtlpg-tests` form one project. Use the
firmware repository's `AGENTS.md` for the shared simulator-driven workflow and
read the tests repository's guide when behaviour crosses that boundary.
Keep their Git histories separate, but record the three revisions, local diffs,
toolchain, board and exact firmware/map pair for a result.

Establish model behaviour from a documented chip contract, an independent
small-program result or a recorded hardware observation. Label approximations
and unmodelled behaviour. Do not teach the model to agree with a firmware bug
or weaken a check to accommodate it. A model correction needs a model regression
here and the affected firmware regression in `rtlpg-tests`. If firmware changes
too, keep the baseline and candidate combinations explicit and check supported
older images. Model-test success alone does not establish firmware compatibility.

## Local checks

From this root with a sibling RTLPlayground checkout, C++20, C11 and Python 3:

```sh
make RTLPG="$PWD/../RTLPlayground" build/rtlsim
make build/test_flash_dev && build/test_flash_dev
make RTLPG="$PWD/../RTLPlayground" test
```

- The first command uses the firmware register header for trace names.
  A missing header gives numeric addresses. After correcting the path,
  force a rebuild with `make -B RTLPG="$PWD/../RTLPlayground" build/rtlsim`.
- The flash model check runs on the host with ASan and UBSan. The full
  [suite](README.md#tests) needs patched SDCC under `$RTLPG/toolchain`
  or `SDCC_DIR` pointing at its bin directory. Run the flash-busy tests
  before standalone coverage checks. They build `busy_good.bin`.
- Without `FW_IMAGE`, image discovery can fail and skip firmware tests.
  Early reset also needs `FW_BOOT_IMAGE`. Pin both to matching builds
  and pass the corresponding `FW_BOARD` JSON for a non-default board.
  Report which checks ran.

## Choosing a test

Use [control mode](README.md#under-test-control) for repeatable inputs at
firmware times. Keep the [protocol](src/ctl/control.h) and
[Python client](tests/rtlsim_ctl.py) in sync. Use disposable flash files
unless persistence across resets is under test.

For forwarding, use [private OVS bridges](README.md#on-a-network) with
virtual peers. Keep physical interfaces out of tests. Check the board's
front-to-physical port mapping. Simulated timing and link state cannot
qualify line rate, flash timing or analog PHY behaviour.
