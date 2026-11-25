# Offline fault injection with real binary file comparisons. No adapter config.
source [find 440iq_first_write_test.tcl]

proc check {condition message} {
    if {![uplevel 1 [list expr $condition]]} { error $message }
}

proc setup_mock {name} {
    global mode registers state s6 s23 erases writes resets resumes sleeps dumped early_halt
    set mode $name
    set registers [dict create 0xE0042000 0x10006434 0xE000ED00 0x410FC241 \
        0x40023C14 0x0FFFAAED 0x40023C18 0x0FFF0000 0x08000000 0x10000810 \
        0x08000004 0x0801F165 0x08020000 0x10000F10 0x08020004 0x081AE649 \
        0x1FFF7A22 2048 0xE0042004 0x20 0xE0042008 0x01001000 \
        0xE000EDFC 0x01000000 0xE000EDF0 0 0xE000ED08 0x08020000 0x40023C00 0]
    if {$mode eq "bad_identity"} { dict set registers 0xE0042000 0 }
    set state running; set s6 original; set s23 original
    if {$mode in {restore_partial restore_outside_bad}} { set s6 erased }
    if {$mode eq "restore_footer_erased"} { set s6 candidate; set s23 erased }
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
            if {$mode eq "cleanup_error" && $address eq "0xE000EDFC"} { error "Injected debug cleanup failure" }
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
    global mode state s6 s23 erases writes
    switch -- $command {
        probe { check {$args eq "0"} "Unexpected bank probe" }
        list {
            set size 0x200000
            if {$mode eq "bad_bank_size"} { set size 0x100000 }
            return [list [dict create name mower.internal driver stm32f2x base 0x08000000 size $size target mower.cpu]]
        }
        info { check {$args eq "0 sectors"} "Unexpected flash info"; return "MOCK_SECTORS_24" }
        erase_sector {
            check {$state eq "halted" && [llength $args] == 3 && [lindex $args 0] == 0 && [lindex $args 1] in {6 23} && [lindex $args 1] == [lindex $args 2]} "Erase outside permitted sectors/halt"
            set sector [lindex $args 1];lappend erases $sector
            if {$sector==6} { set s6 erased } else { set s23 erased }
            if {$mode eq "erase_error" && [llength $erases]==1} { error "Injected erase failure" }
        }
        write_bank {
            check {$state eq "halted" && [lindex $args 0] == 0 && [llength $args] == 3} "Unexpected write bank"
            set filename [file tail [lindex $args 1]];set offset [lindex $args 2]
            check {[file size [lindex $args 1]]==0x20000} "Wrong sector write size"
            check {[regexp {^(candidate|original)-sector-(06|23)\.bin$} $filename match phase number]} "Unexpected write file"
            set sector [expr {$number eq "06" ? 6 : 23}]
            check {($sector==6 && $offset==0x40000) || ($sector==23 && $offset==0x1E0000)} "Wrong write offset"
            lappend writes $filename
            if {$mode eq "write_error" && [llength $writes]==1} { error "Injected program failure" }
            if {$mode eq "restore_write_error" && $phase eq "original"} { error "Injected restore program failure" }
            if {$sector==6} { set s6 $phase } else { set s23 $phase }
        }
        default { error "Forbidden/unexpected flash command: $command" }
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
    global fw_test_root fw_artifacts mode s6 s23 dumped
    incr dumped
    if {$bytes==0x200000} {
        check {$address==0x08000000} "Unexpected full-read base"
        set source [file join $fw_test_root fixtures "$s6-$s23.bin"]
        if {$mode in {baseline_mismatch restore_outside_bad}} { set source [file join $fw_test_root fixtures outside-bad.bin] }
        if {$mode eq "corrupt_full_verify" && [string match *candidate-before-boot.bin $path]} { set source [file join $fw_test_root fixtures outside-bad.bin] }
        if {$mode eq "postboot_mismatch" && [string match *candidate-after-boot.bin $path]} { set source [file join $fw_artifacts original-full.bin] }
        if {$mode eq "short_read" && $dumped==1} { set source [file join $fw_test_root fixtures short.bin] }
    } else {
        check {$bytes==0x20000 && ($address==0x08040000 || $address==0x081E0000)} "Unexpected sector read"
        set number 06;set phase $s6
        if {$address==0x081E0000} { set number 23;set phase $s23 }
        set source [file join $fw_artifacts "$phase-sector-$number.bin"]
        if {$mode eq "corrupt_sector_verify"} { set source [file join $fw_test_root fixtures bad-sector.bin] }
    }
    file copy $source $path
}

set fw_artifacts [file normalize [file join $fw_test_root .. artifacts]]
set cases {normal bad_identity bad_bank_size baseline_mismatch short_read wrong_reset_pc reset_error cache_enabled erase_error write_error corrupt_sector_verify corrupt_full_verify app_timeout boot_halts postboot_mismatch restore_write_error cleanup_error restore_original restore_partial restore_footer_erased restore_outside_bad}
foreach case_name $cases {
    setup_mock $case_name
    set run [file join $fw_test_root $case_name];file mkdir $run
    set stage cycle
    if {[string match restore_* $case_name] && $case_name ne "restore_write_error"} { set stage restore }
    set failed [catch {mower_first_write $fw_artifacts $run $stage} reason]
    if {$case_name in {normal restore_original restore_partial restore_footer_erased}} {
        check {!$failed && $state eq "running" && $s6 eq "original" && $s23 eq "original"} "Successful case $case_name failed: $reason"
        check {[dict get $registers 0xE0042004]==0x20 && [dict get $registers 0xE0042008]==0x01001000 && [dict get $registers 0xE000EDFC]==0x01000000} "Successful cleanup mismatch"
        if {$case_name eq "normal"} { check {$erases eq "6 23 6 23" && $resets eq "init halt init halt" && $resumes==2} "Wrong normal program/reset sequence" }
        if {$case_name eq "restore_original"} { check {[llength $writes]==0} "Unnecessary original rewrite" }
        if {$case_name eq "restore_partial"} { check {$erases eq "6"} "Partial restore wrote an unchanged sector" }
    } else {
        check {$failed} "Injected failure was silently accepted"
        if {$case_name in {bad_identity bad_bank_size baseline_mismatch short_read wrong_reset_pc reset_error cache_enabled restore_outside_bad}} {
            check {[llength $erases]==0 && [llength $writes]==0} "Failed preflight caused a flash change"
        }
        if {$case_name in {erase_error write_error corrupt_sector_verify corrupt_full_verify app_timeout boot_halts postboot_mismatch restore_write_error restore_outside_bad}} {
            check {$state eq "halted" && $fw_dirty} "Failure after erase/unknown recovery resumed unsafe firmware"
            check {([dict get $registers 0xE0042008]&0x1800)==0x1800} "Watchdogs not held for restoration"
        }
    }
    echo "OFFLINE_WRITE_TEST_PASS $case_name"
}
echo "OFFLINE_WRITE_TESTS_PASSED_21"
shutdown
