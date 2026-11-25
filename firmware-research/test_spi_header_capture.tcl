# No target/adapter config. Every target, reset and flash operation is mocked.
source [find 440iq_spi_header_capture.tcl]
proc hcheck {condition message} {if {![uplevel 1 [list expr $condition]]} {error $message}}
proc setup_header_mock {name} {
 global hmode hregs hstate hpc hreason hphase hbps hresets hflags hdumps hsleeps
 set hmode $name; set hstate running; set hpc 0x081AE648; set hreason debug-request; set hphase initial
 set hbps {}; set hresets {}; set hflags {}; set hdumps 0; set hsleeps 0
 set hregs [dict create 0xE0042000 0x10006434 0xE000ED00 0x410FC241 0x40023C14 0x0FFFAAED 0x40023C18 0x0FFF0000 0x08000000 0x10000810 0x08000004 0x0801F165 0x08020000 0x10000F10 0x08020004 0x081AE649 0x1FFF7A22 2048 0x0801F164 0x4803 0x0801F166 0x4780 0x0801CCBC 0xB570 0x0801CE1C 0x4680 0x40023874 3 0xE0042004 0x20 0xE0042008 0x1000 0xE000EDFC 0x01000000 0xE000EDF0 0 0xE000ED08 0x08020000 0x20000000 46774]
 if {$hmode eq "bad_identity"} {dict set hregs 0xE0042000 0}
 if {$hmode eq "bad_code"} {dict set hregs 0x0801CE1C 0}
}
proc mower.cpu {args} {
 global hmode hregs hstate hpc
 switch -- [lindex $args 0] {
  read_memory {return [list [dict get $hregs [lindex $args 1]]]}
  write_memory {
   set a [lindex $args 1];set w [lindex $args 2];set v [lindex [lindex $args 3] 0]
   hcheck {[llength [lindex $args 3]]==1} "Write count outside scope"
   if {$a eq "0x20000000"} {
    global hflags;hcheck {$w==16 && $v in {0 46774}} "RAM write outside boot flag"
    lappend hflags $v
    if {$hmode eq "flag_failure" && $v==0} {set v 1}
   } else {
    hcheck {$w==32 && $a in {0xE0042004 0xE0042008 0xE000EDFC}} "Unexpected debug write"
    if {$hmode eq "cleanup_failure" && $a eq "0xE000EDFC" && $v==0x01000000} {error "Injected debug cleanup failure"}
   }
   dict set hregs $a $v
  }
  arp_poll {}
  curstate {return $hstate}
  get_reg {
   hcheck {$hstate eq "halted"} "Register read without halt"
   set r0 0x00000001
   if {$hmode eq "read_failure"} {set r0 0x00000000}
   return [dict create pc $hpc msp 0x10000810 r0 $r0]
  }
  default {error "Unexpected target command"}
 }
}
proc flash {name args} {
 switch -- $name {
  probe {hcheck {$args eq "0"} "Wrong bank"}
  list {return [list [dict create driver stm32f2x base 0x08000000 size 0x200000 target mower.cpu]]}
  info {return MOCK_READ_ONLY_FLASH_INFO}
  default {error "Any erase/program/other flash command is forbidden"}
 }
}
proc reset {mode} {
 global hstate hpc hregs hresets hphase hreason hmode
 hcheck {$mode in {init halt run}} "Reset mode outside scope"
 lappend hresets $mode;hcheck {[llength $hresets]<=3} "Reset budget exceeded"
 set hstate halted;set hpc 0x0801F164;dict set hregs 0xE000EDF0 0x20000;dict set hregs 0xE000ED08 0
 set hreason debug-request
 if {$mode eq "run"} {
  global hbps;hcheck {[dict exists $hbps 0x0801F164]} "Safe reset lacked hardware breakpoint"
  set hphase proof;set hreason breakpoint
  if {$hmode eq "wrong_halt_reason"} {set hreason debug-request}
 }
}
proc bp {address length kind} {
 global hbps hmode
 hcheck {$address in {0x0801CCBC 0x0801CE1C} && $length==2 && $kind eq "hw"} "Breakpoint outside pinned code"
 if {$hmode eq "bp_failure"} {error "Injected breakpoint failure"}
 dict set hbps $address 1
}
proc rbp {address} {global hbps;dict unset hbps $address}
proc cortex_m {name value} {
 global hregs
 hcheck {$name eq "vector_catch" && $value in {none reset}} "Unexpected core configuration"
 dict set hregs 0xE000EDFC [expr {0x01000000 | ($value eq "reset")}]
}
proc wait_halt {timeout} {
 global hstate hmode hphase
 hcheck {$timeout==5000} "Unbounded halt wait"
 if {$hmode eq "header_timeout" && $hphase eq "header"} {error "Injected halt timeout"}
 hcheck {$hstate eq "halted"} "Expected bounded halt missing"
}
proc poll {} {global hstate hreason;echo "target $hstate due to $hreason"}
proc resume {} {
 global hstate hphase hpc hreason hregs hmode hbps
 if {$hphase eq "initial" && [dict exists $hbps 0x0801CCBC]} {
  set hphase proof;set hstate halted;set hpc 0x0801CCBC;set hreason breakpoint
  dict set hregs 0xE000EDF0 0x20000
  if {$hmode eq "wrong_halt_reason"} {set hreason debug-request}
  if {$hmode eq "startup_flag_lost"} {dict set hregs 0x20000000 0}
 } elseif {[dict get $hregs 0x20000000]==0} {
  hcheck {[dict exists $hbps 0x0801CE1C]} "Loader resumed without capture breakpoint"
  set hphase header;set hstate halted;set hpc 0x0801CE1C;set hreason breakpoint
  dict set hregs 0xE000EDF0 0x20000
  if {$hmode eq "wrong_header_pc"} {set hpc 0x0801CF5C}
  if {$hmode eq "header_timeout"} {set hstate running;dict set hregs 0xE000EDF0 0}
 } else {
  set hphase app;set hstate running;dict set hregs 0xE000EDF0 0
  dict set hregs 0xE000ED08 [expr {$hmode eq "app_timeout" ? 0 : 0x08020000}]
  if {$hmode eq "app_halts"} {set hstate halted;dict set hregs 0xE000EDF0 0x20000}
 }
}
proc halt {timeout} {global hstate hregs;hcheck {$timeout==500} "Unexpected halt";set hstate halted;dict set hregs 0xE000EDF0 0x20000}
proc adapter {name value} {hcheck {$name eq "speed" && $value==100} "Unexpected adapter change"}
proc sleep {ms} {global hsleeps;incr hsleeps;hcheck {$ms==500 && $hsleeps<=60} "Unbounded startup wait"}
proc dump_image {path address bytes} {
 global header_test_root hmode hdumps
 incr hdumps;hcheck {$hdumps==1 && $address==0x200178AC && $bytes==24} "Read outside24-byte buffer"
 set name erased.bin
 if {$hmode eq "nonempty"} {set name nonempty.bin}
 if {$hmode eq "short_dump"} {set name short.bin}
 file copy [file join $header_test_root header-fixtures $name] $path
}
set cases {erased nonempty read_failure bad_identity bad_code wrong_halt_reason startup_flag_lost bp_failure flag_failure wrong_header_pc header_timeout app_timeout app_halts short_dump cleanup_failure}
set count 0
foreach test_case $cases {
 setup_header_mock $test_case
 set run [file join $header_run_root $test_case];file mkdir $run
 set failed [catch {mower_spi_header_capture $run} reason]
 if {$test_case in {erased nonempty read_failure}} {
  hcheck {!$failed && $hstate eq "running" && [dict size $hbps]==0} "Normal read did not return safely: $test_case $reason"
  hcheck {$hflags eq "46774 0 46774" && $hresets eq "init halt" && $hdumps==1} "Unexpected read/reset sequence"
  hcheck {[dict get $hregs 0xE0042004]==0x20 && [dict get $hregs 0xE0042008]==0x1000 && [dict get $hregs 0xE000EDFC]==0x01000000} "Debug values not restored"
 } else {
  hcheck {$failed} "Failure silently accepted: $test_case"
  if {$test_case in {bad_identity bad_code}} {hcheck {$hflags eq "" && $hresets eq ""} "Preflight failure changed target"} else {
   hcheck {$hstate eq "halted" && [dict get $hregs 0x20000000]==46774} "Failure did not hold with normal-app flag: $test_case"
  }
  if {$test_case in {wrong_halt_reason startup_flag_lost bp_failure flag_failure}} {hcheck {$hdumps==0} "Unsafe header claim after failed guard"}
 }
 incr count;echo "OFFLINE_SPI_HEADER_PASS $test_case"
}
echo "OFFLINE_SPI_HEADER_TESTS_PASSED_$count"
shutdown
