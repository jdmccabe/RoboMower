# Reuse the existing no-hardware target/flash mocks, excluding their test runner.
set f [open [find test_spi_header_capture.tcl] r];set mock_source [read $f];close $f
set split [string first "set cases \{" $mock_source]
if {$split < 0} {error "Existing mock definitions not found"}
eval [string range $mock_source 0 [expr {$split-1}]]
source [find boot_watchdog_trace.tcl]
proc bp {address length kind} {
 global hbps hmode
 hcheck {$address in {0x08007564 0x0801CCBC} && $length==2 && $kind eq "hw"} "Breakpoint outside startup-only scope"
 if {$hmode eq "bp_failure"} {error "Injected breakpoint failure"}
 dict set hbps $address 1
}
proc resume {} {
 global hstate hphase hpc hreason hregs hmode hbps
 hcheck {[dict get $hregs 0x20000000]==46774} "Installer path must stay disabled"
 set hstate halted;set hreason breakpoint;dict set hregs 0xE000EDF0 0x20000
 if {$hphase eq "initial"} {
  hcheck {[dict exists $hbps 0x08007564]} "Policy breakpoint missing"
  set hphase policy;set hpc 0x08007564
  dict set hregs 0x40023874 [expr {$hmode eq "missing_software_flag" ? 0x24000000 : 0x14000000}]
  if {$hmode eq "wrong_policy_pc"} {set hpc 0x0801F164}
  if {$hmode eq "wrong_policy_reason"} {set hreason debug-request}
  if {$hmode eq "changed_policy_flag"} {dict set hregs 0x20000000 0}
 } elseif {$hphase eq "policy"} {
  hcheck {[dict exists $hbps 0x0801CCBC]} "Selector breakpoint missing"
  set hphase selector;set hpc 0x0801CCBC;dict set hregs 0x40023874 0x04000000
  if {$hmode eq "wrong_selector_pc"} {set hpc 0x0801F164}
  if {$hmode eq "changed_selector_flag"} {dict set hregs 0x20000000 0}
 } else {
  set hphase app;set hstate running;dict set hregs 0xE000EDF0 0
  dict set hregs 0xE000ED08 [expr {$hmode eq "app_timeout" ? 0 : 0x08020000}]
  if {$hmode eq "app_halts"} {set hstate halted;dict set hregs 0xE000EDF0 0x20000}
 }
}
set count 0
foreach test_case {normal wrong_policy_pc wrong_policy_reason missing_software_flag changed_policy_flag wrong_selector_pc changed_selector_flag app_timeout app_halts cleanup_failure bp_failure} {
 setup_header_mock $test_case
 dict set hregs 0x08007564 0xB510;dict set hregs 0x0801CCBC 0xB570
 set failed [catch {mower_boot_watchdog_trace} reason]
 if {$test_case eq "normal"} {
  hcheck {!$failed && $hstate eq "running" && [dict size $hbps]==0} "Normal startup trace failed"
  hcheck {$hflags eq "46774" && $hresets eq "init" && $hdumps==0} "Trace exceeded startup-only scope"
 } else {
  hcheck {$failed && $hstate eq "halted" && [dict get $hregs 0x20000000]==46774} "Trace failure not held safely: $test_case $reason"
 }
 incr count;echo "OFFLINE_WATCHDOG_TRACE_PASS $test_case"
}
echo "OFFLINE_WATCHDOG_TRACE_TESTS_PASSED_$count"
shutdown
