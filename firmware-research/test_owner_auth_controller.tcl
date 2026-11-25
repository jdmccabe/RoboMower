# Offline fault injection only. Uses no adapter or target configuration.
source [find 440iq_owner_auth.tcl]
proc check {condition message} {
 if {![uplevel 1 [list expr $condition]]} { error $message }
}
proc setup_mock {name} {
 global mode registers state sector_states erases writes resets resumes sleeps dumped early_halt
 set mode $name
 set registers [dict create 0xE0042000 0x10006434 0xE000ED00 0x410FC241 0x40023C14 0x0FFFAAED 0x40023C18 0x0FFF0000 0x08000000 0x10000810 0x08000004 0x0801F165 0x08020000 0x10000F10 0x08020004 0x081AE649 0x1FFF7A22 2048 0xE0042004 0x20 0xE0042008 0x01001000 0xE000EDFC 0x01000000 0xE000EDF0 0 0xE000ED08 0x08020000 0x40023C00 0]
 if {$mode eq "bad_identity"} {dict set registers 0xE0042000 0}
 set state running; set sector_states [dict create 5 original 6 original 21 original 23 original]
 if {$mode in {restore_partial restore_outside_bad}} {dict set sector_states 5 erased}
 if {$mode eq "restore_footer_erased"} {set sector_states [dict create 5 candidate 6 candidate 21 candidate 23 erased]}
 set erases {}; set writes {}; set resets {}; set resumes 0; set sleeps 0
 set dumped 0; set early_halt 0
}
proc mower.cpu {args} {
    global mode registers state early_halt resumes
    switch -- [lindex $args 0] {
        read_memory { return [list [dict get $registers [lindex $args 1]]] }
        write_memory {
            set address [lindex $args 1]; set value [lindex [lindex $args 3] 0]
            check {$address in {0xE0042004 0xE0042008 0xE000EDFC}} "Unexpected explicit memory write"
            check {[lindex $args 2] == 32 && [llength [lindex $args 3]] == 1} "Unexpected write width/count"
            if {$mode in {cleanup_error install_cleanup_error} && $address eq "0xE000EDFC"} { error "Injected debug cleanup failure" }
            dict set registers $address $value
        }
        arp_poll {
            if {$mode eq "boot_halts" && $resumes > 0 && !$early_halt} {
                set early_halt 1; set state halted; dict set registers 0xE000EDF0 0x20000
            }
        }
        curstate { return $state }
        get_reg {
            check {$state eq "halted" && [lindex $args 2] eq "pc msp"} "Unexpected core-register query"
            set pc 0x0801F164
            if {$mode eq "wrong_reset_pc"} { set pc 0x0801F168 }
            return [dict create pc $pc msp 0x10000810]
        }
        default { error "Unexpected target command" }
    }
}

proc flash {command args} {
 global mode state sector_states erases writes
 switch -- $command {
  probe {check {$args eq "0"} "Unexpected bank probe"}
  list {
   set size 0x200000
   if {$mode eq "bad_bank_size"} {set size 0x100000}
   return [list [dict create driver stm32f2x base 0x08000000 size $size target mower.cpu]]
  }
  info {check {$args eq "0 sectors"} "Unexpected flash inventory";return MOCK_24_SECTORS}
  erase_sector {
   check {$state eq "halted" && [llength $args]==3 && [lindex $args 0]==0 && [lindex $args 1] in {5 6 21 23} && [lindex $args 1]==[lindex $args 2]} "Erase outside four sectors/halt"
   set sector [lindex $args 1];lappend erases $sector;dict set sector_states $sector erased
   if {($mode eq "erase_error" && [llength $erases]==1) || ($mode eq "erase_third" && [llength $erases]==3) || ($mode eq "erase_fourth" && [llength $erases]==4)} {error "Injected erase failure"}
  }
  write_bank {
   check {$state eq "halted" && [llength $args]==3 && [lindex $args 0]==0} "Unexpected write"
   set filename [file tail [lindex $args 1]];set offset [lindex $args 2]
   check {[file size [lindex $args 1]]==0x20000} "Wrong sector length"
   check {[regexp {^(candidate|original)-sector-(05|06|21|23)\.bin$} $filename match phase number]} "Unexpected sector artifact"
   scan $number %d sector
   set offsets [dict create 5 0x20000 6 0x40000 21 0x1A0000 23 0x1E0000]
   check {$offset==[dict get $offsets $sector]} "Wrong sector offset"
   lappend writes $filename
   if {($mode eq "write_error" && [llength $writes]==1) || ($mode eq "write_third" && [llength $writes]==3) || ($mode eq "write_fourth" && [llength $writes]==4) || ($mode eq "restore_write_error" && $phase eq "original")} {error "Injected program failure"}
   dict set sector_states $sector $phase
  }
  default {error "Forbidden flash command: $command"}
 }
}
proc reset {argument} {
    global mode registers state resets
    check {$argument in {init halt}} "Unexpected reset mode"
    lappend resets $argument
    check {[llength $resets]<=4} "Unexpected reset retry"
    set state halted;dict set registers 0xE000EDF0 0x20000;dict set registers 0xE000ED08 0
    if {$mode eq "reset_error"} { error "Injected reset failure" }
    if {$mode eq "cache_enabled"} { dict set registers 0x40023C00 0x600 }
}
proc resume {} {
    global mode registers state resumes
    incr resumes
    set state running;dict set registers 0xE000EDF0 0
    if {$mode ne "app_timeout"} { dict set registers 0xE000ED08 0x08020000 }
}
proc halt {timeout} {
    global registers state
    check {$timeout==500} "Unexpected halt timeout"
    set state halted;dict set registers 0xE000EDF0 0x20000
}
proc sleep {milliseconds} {
    global sleeps
    incr sleeps
    check {$milliseconds==500 && $sleeps<=60} "Unbounded startup polling"
}
proc adapter {command speed} { check {$command eq "speed" && $speed in {100 500}} "Unexpected adapter operation" }

proc dump_image {path address bytes} {
 global owner_test_root owner_artifacts mode sector_states dumped
 incr dumped
 if {$bytes==0x200000} {
  check {$address==0x08000000} "Wrong full-image base"
  set parts {};foreach n {5 6 21 23} {lappend parts [dict get $sector_states $n]}
  set source [file join $owner_test_root controller-fixtures "[join $parts -].bin"]
  if {$mode in {baseline_mismatch restore_outside_bad} || ($mode eq "corrupt_full_verify" && [string match *candidate-before-boot.bin $path])} {set source [file join $owner_test_root controller-fixtures outside-bad.bin]}
  if {$mode eq "postboot_mismatch" && [string match *candidate-after-boot.bin $path]} {set source [file join $owner_artifacts original-full.bin]}
  if {$mode eq "short_read" && $dumped==1} {set source [file join $owner_test_root controller-fixtures short.bin]}
 } else {
  set numbers [dict create 0x08020000 5 0x08040000 6 0x081A0000 21 0x081E0000 23]
  set number 0
  foreach {base sector} $numbers {if {$address==$base} {set number $sector}}
  check {$bytes==0x20000 && $number in {5 6 21 23}} "Unexpected sector read"
  set phase [dict get $sector_states $number]
  set source [file join $owner_artifacts [format "%s-sector-%02d.bin" $phase $number]]
  if {$mode eq "corrupt_sector_verify"} {set source [file join $owner_test_root controller-fixtures bad-sector.bin]}
 }
 file copy $source $path
}

set owner_artifacts [file join $owner_test_root auth-artifacts]
set cases {normal install_success bad_identity bad_bank_size baseline_mismatch short_read wrong_reset_pc reset_error cache_enabled erase_error erase_third erase_fourth write_error write_third write_fourth corrupt_sector_verify corrupt_full_verify app_timeout boot_halts postboot_mismatch restore_write_error cleanup_error install_cleanup_error restore_original restore_partial restore_footer_erased restore_outside_bad}
set count 0
foreach case_name $cases {
 setup_mock $case_name
 set run [file join $owner_run_root $case_name];file mkdir $run
 set stage cycle
 if {$case_name in {install_success install_cleanup_error}} {set stage install}
 if {[string match restore_* $case_name] && $case_name ne "restore_write_error"} {set stage restore}
 set failed [catch {mower_owner_auth $owner_artifacts $run $stage} reason]
 if {$case_name in {normal install_success restore_original restore_partial restore_footer_erased}} {
  set expected original
  if {$case_name eq "install_success"} {set expected candidate}
  check {!$failed && $state eq "running" && !$fw_dirty} "Successful case failed: $case_name $reason"
  foreach n {5 6 21 23} {check {[dict get $sector_states $n] eq $expected} "Wrong final sector state"}
  check {[dict get $registers 0xE0042004]==0x20 && [dict get $registers 0xE0042008]==0x01001000 && [dict get $registers 0xE000EDFC]==0x01000000} "Debug cleanup mismatch"
  if {$case_name eq "normal"} {check {$erases eq "5 6 21 23 5 6 21 23" && $resets eq "init halt init halt" && $resumes==2} "Wrong cycle sequence"}
  if {$case_name eq "install_success"} {check {$erases eq "5 6 21 23" && $resets eq "init halt" && $resumes==1} "Wrong install sequence"}
  if {$case_name eq "restore_original"} {check {[llength $writes]==0} "Unnecessary original rewrite"}
  if {$case_name eq "restore_partial"} {check {$erases eq "5"} "Partial restore touched unchanged sectors"}
 } else {
  check {$failed} "Injected failure silently accepted: $case_name"
  if {$case_name in {bad_identity bad_bank_size baseline_mismatch short_read wrong_reset_pc reset_error cache_enabled restore_outside_bad}} {check {[llength $erases]==0 && [llength $writes]==0} "Preflight failure caused flash change"}
  if {$case_name in {erase_error erase_third erase_fourth write_error write_third write_fourth corrupt_sector_verify corrupt_full_verify app_timeout boot_halts postboot_mismatch restore_write_error restore_outside_bad}} {
   check {$state eq "halted" && $fw_dirty} "Unsafe resume after failure: $case_name"
   check {([dict get $registers 0xE0042008]&0x1800)==0x1800} "Watchdogs not held for restoration"
  }
  if {$case_name eq "install_cleanup_error"} {check {$state eq "running" && [llength $writes]==4} "Cleanup failure caused extra writes"}
 }
 incr count;echo "OFFLINE_OWNER_AUTH_CONTROLLER_PASS $case_name"
}
echo "OFFLINE_OWNER_AUTH_CONTROLLER_TESTS_PASSED_$count"
shutdown
