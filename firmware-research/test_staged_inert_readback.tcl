# Reuse no-hardware controller mocks. Never configure a real adapter or target.
set f [open [find test_spi_header_capture.tcl] r];set source_text [read $f];close $f
set split [string first "set cases \{" $source_text]
if {$split<0} {error "Existing mock definitions missing"}
eval [string range $source_text 0 [expr {$split-1}]]
source [find staged_inert_readback.tcl]
rename mower.cpu base_mock_cpu
proc mower.cpu {args} {
 global hphase hmode
 if {[lindex $args 0] eq "read_memory" && [lindex $args 1] eq "0x200178AC"} {
  global expected_sum
  if {$hmode eq "bad_header"} {return {0 135168 0 0 24 0}}
  set fields [list 1 135168 $expected_sum 0 24];set sum 0
  foreach word $fields {foreach shift {0 8 16 24} {incr sum [expr {($word>>$shift)&255}]}}
  lappend fields $sum;return $fields
 }
 set result [base_mock_cpu {*}$args]
 if {[lindex $args 0] eq "get_reg" && $hphase eq "body" && $hmode eq "body_read_failure"} {dict set result r0 0}
 return $result
}
proc bp {address length kind} {
 global hbps
 hcheck {$address in {0x0801CCBC 0x0801CE1C 0x0801CF76} && $length==2 && $kind eq "hw"} "Unexpected readback breakpoint"
 dict set hbps $address 1
}
rename resume base_mock_resume
proc resume {} {
 global hphase hstate hpc hreason hregs hmode hbps
 if {$hphase eq "header" && [dict exists $hbps 0x0801CF76]} {
  set hphase body;set hstate halted;set hpc 0x0801CF76;set hreason breakpoint
  if {$hmode eq "wrong_body_pc"} {set hpc 0x0801CF98}
  if {$hmode eq "wrong_body_reason"} {set hreason debug-request}
 } else {base_mock_resume}
}
proc dump_image {path address size} {
 global readback_root hmode
 if {$address==0x200178AC && $size==24} {file copy [file join $readback_root expected-header.bin] $path} elseif {$address==0xC0000000 && $size==135168} {
  set name expected-payload.bin;if {$hmode eq "body_mismatch"} {set name wrong-payload.bin}
  file copy [file join $readback_root $name] $path
 } else {error "Dump outside fixed staged buffers"}
}
set count 0
foreach test_case {normal bad_header body_read_failure wrong_body_pc wrong_body_reason body_mismatch app_timeout cleanup_failure} {
 setup_header_mock $test_case;dict set hregs 0x0801CF76 4
 set run [file join $readback_root $test_case];file mkdir $run
 file copy [file join $readback_root expected-payload.bin] [file join $run expected-payload.bin]
 set failed [catch {mower_staged_inert_readback $run $expected_sum} reason]
 if {$test_case eq "normal"} {
  hcheck {!$failed && $hstate eq "running" && [dict size $hbps]==0} "Readback did not return safely: $reason"
  hcheck {$hflags eq "46774 0 46774" && $hresets eq "init halt"} "Readback exceeded fixed reset/flag scope"
 } else {hcheck {$failed && $hstate eq "halted" && [dict get $hregs 0x20000000]==46774} "Readback failure not held safely: $test_case $reason"}
 incr count;echo "OFFLINE_STAGED_READBACK_PASS $test_case"
}
echo "OFFLINE_STAGED_READBACK_TESTS_PASSED_$count"
shutdown
