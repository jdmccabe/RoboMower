# Reuse offline target mocks. All physical operations, including remote restart,
# are modeled; the production observer must issue no reset or flash command.
set f [open [find test_spi_header_capture.tcl] r];set text [read $f];close $f
set split [string first "set cases \{" $text];if {$split<0} {error "Mock definitions missing"}
eval [string range $text 0 [expr {$split-1}]]
source [find inert_handoff.tcl]
rename mower.cpu old_mock_cpu
proc mower.cpu {args} {
 global hphase hmode hregs hstate hpc release_count
 set op [lindex $args 0]
 if {$op eq "read_memory" && [lindex $args 1]==0x100007B8} {
  if {$hmode eq "bad_header"} {return {1 1 0 0 24 0}}
  return {1 135168 17228927 0 24 405}
 }
 if {$op eq "get_reg"} {
  set sp 0x100007B8
  if {$hphase in {handoff park}} {set sp 0x2004F000}
  if {$hphase eq "reset"} {set sp 0x10000810}
  if {$hmode eq "bad_entry" && $hphase eq "handoff"} {set sp 0}
  return [dict create pc $hpc msp $sp r0 [expr {$hmode eq "body_failed" ? 0 : 1}] r8 0x20000009 primask 1]
 }
 if {$op eq "write_memory" && [lindex $args 1]==0x20000104} {
  hcheck {[lindex $args 2]==32 && [lindex $args 3] eq "1"} "Unexpected release write"
  incr release_count;hcheck {$release_count==1} "Release replayed";dict set hregs 0x20000104 1;return
 }
 return [old_mock_cpu {*}$args]
}
proc reset {args} {error "Any Pico reset is forbidden in this observer"}
proc bp {address size kind} {global hbps;hcheck {$address in {0x0801CF76 0x0801CFA8} && $size==2 && $kind eq "hw"} "Wrong handoff breakpoint";dict set hbps $address 1}
proc wait_halt {timeout} {
 global hphase hmode hstate hpc hreason hregs hbps
 hcheck {$timeout in {45000 5000}} "Unbounded observer wait"
 if {$timeout==45000} {
  hcheck {[dict exists $hbps 0x0801CF76]} "Observer not armed before remote restart"
  set hphase body;set hstate halted;set hpc 0x0801CF76;set hreason breakpoint
  dict set hregs 0xE000EDF0 0x20000;dict set hregs 0x20000000 0
 }
 hcheck {$hstate eq "halted"} "Bounded halt not reached"
}
proc resume {} {
 global hphase hmode hstate hpc hreason hregs
 set hreason breakpoint
 switch -- $hphase {
  body {set hphase handoff;set hpc 0x0801CFA8;dict set hregs 0x20000100 0}
  handoff {
   set hphase park;set hstate running;set hpc 0x20000048;dict set hregs 0xE000EDF0 0
   dict set hregs 0x20000100 [expr {$hmode eq "bad_marker" ? 0 : 0x434F4458}]
   dict set hregs 0x20000000 46774
  }
  park {
   hcheck {[dict get $hregs 0x20000104]==1} "Reset without release"
   set hphase reset;set hstate halted;set hpc 0x0801F164;dict set hregs 0xE000EDF0 0x20000
   dict set hregs 0x40023874 0x14000000
   if {$hmode eq "bad_reset_flag"} {dict set hregs 0x20000000 0}
  }
  reset {
   set hphase app;set hstate running;dict set hregs 0xE000EDF0 0
   dict set hregs 0xE000ED08 [expr {$hmode eq "app_timeout" ? 0 : 0x08020000}]
  }
  default {error "Unexpected resume phase"}
 }
}
proc sleep {ms} {hcheck {$ms in {100 500}} "Unexpected observer delay"}
proc adapter {name speed} {hcheck {$name eq "speed" && $speed in {100 500}} "Unexpected adapter operation"}
proc dump_image {path address size} {
 global inert_test_root hmode
 if {$address==0xC0000000 && $size==135168} {set name expected-payload.bin;if {$hmode eq "body_mismatch"} {set name wrong-payload.bin}} elseif {$address==0x20000000 && $size==135168} {set name expected-entered.bin;if {$hmode eq "ram_mismatch"} {set name wrong-payload.bin}} elseif {$address==0x08000000 && $size==0x200000} {set name expected-flash.bin;if {$hmode eq "flash_mismatch"} {set name wrong-flash.bin}} else {error "Unexpected dump range"}
 file copy [file join $inert_test_root $name] $path
}
set count 0
foreach test_case {normal body_failed bad_header body_mismatch bad_entry bad_marker ram_mismatch bad_reset_flag app_timeout flash_mismatch cleanup_failure} {
 setup_header_mock $test_case;set release_count 0
 dict set hregs 0x0801CF76 4;dict set hregs 0x0801CFA8 0x47C0;dict set hregs 0x20000104 0
 set run [file join $inert_test_root $test_case];file mkdir $run
 foreach name {expected-payload.bin expected-entered.bin expected-flash.bin} {file copy [file join $inert_test_root $name] [file join $run $name]}
 set failed [catch {mower_inert_handoff $run} reason]
 if {$test_case eq "normal"} {
  hcheck {!$failed && $hstate eq "running" && [dict size $hbps]==0} "Inert observer failed: $reason"
  hcheck {$hflags eq "" && $hresets eq "" && $release_count==1} "Observer injected a boot flag/reset or replayed release"
 } else {
  hcheck {$failed && $hstate eq "halted" && [dict get $hregs 0x20000000]==46774} "Failed observer not held safely: $test_case $reason"
 }
 incr count;echo "OFFLINE_INERT_OBSERVER_PASS $test_case"
}
echo "OFFLINE_INERT_OBSERVER_TESTS_PASSED_$count"
shutdown
