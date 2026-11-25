# Offline Jim Tcl fault injection; never loads an adapter or initializes USB.
source [find 440iq_reset_recovery_check.tcl]

proc check {condition message} {
    if {![uplevel 1 [list expr $condition]]} { error $message }
}

proc setup_mock {case_name} {
    global mode memory state writes reset_count resume_count dump_count sleeps startup_polls early_halt_fired
    set mode $case_name
    set memory [dict create \
        0xE0042000 0x10006434 0xE000ED00 0x410FC241 \
        0x1FFF7A22 2048 0x40023C14 0x0FFFAAED 0x40023C18 0x0FFF0000 \
        0x08000000 0x10000810 0x08000004 0x0801F165 \
        0x08020000 0x10000F10 0x08020004 0x081AE649 \
        0x081FFF00 1 0x081FFF04 0x18F17E 0x081FFF08 0x0A3E1CEC 0x081FFF0C 0x2D8 \
        0xE000ED08 0x08020000 0xE0042004 0x20 0xE0042008 0x01000000 \
        0xE000EDFC 0x01000000 0xE000EDF0 0]
    set state running
    if {$mode eq "identity_mismatch"} { dict set memory 0xE0042000 0 }
    if {$mode eq "footer_mismatch"} { dict set memory 0x081FFF08 0 }
    if {$mode eq "already_halted"} { set state halted; dict set memory 0xE000EDF0 0x20000 }
    set writes {}; set reset_count 0; set resume_count 0; set dump_count 0
    set sleeps 0; set startup_polls 0; set early_halt_fired 0
}

proc mower.cpu {args} {
    global mode memory state writes resume_count startup_polls early_halt_fired
    set command [lindex $args 0]
    switch -- $command {
        read_memory { return [list [dict get $memory [lindex $args 1]]] }
        write_memory {
            set address [lindex $args 1]
            set value [lindex [lindex $args 3] 0]
            check {$address in {0xE0042004 0xE0042008 0xE000EDFC}} "Unexpected memory-write address"
            check {[lindex $args 2] == 32 && [llength [lindex $args 3]] == 1} "Unexpected write size"
            lappend writes [list $address $value]
            if {$mode eq "temp_write_error" && $address eq "0xE0042004" && $value == 0x27} {
                dict set memory $address $value
                error "Injected temporary-setting failure"
            }
            if {$mode eq "restore_error" && $address eq "0xE000EDFC"} { error "Injected restore failure" }
            dict set memory $address $value
            return
        }
        curstate { return $state }
        arp_poll {
            if {$resume_count > 0} {
                incr startup_polls
                if {$mode eq "early_halt" && $startup_polls >= 2 && !$early_halt_fired} {
                    set early_halt_fired 1
                    set state halted
                    dict set memory 0xE000EDF0 0x20000
                }
            }
            return
        }
        get_reg {
            check {$state eq "halted" && [lindex $args 1] eq "-force" && [lindex $args 2] eq "pc msp"} "Unexpected register query"
            set pc 0x0801F164; set msp 0x10000810
            if {$mode eq "wrong_pc"} { set pc 0x0801F168 }
            if {$mode eq "wrong_msp"} { set msp 0x20000100 }
            return [dict create pc $pc msp $msp]
        }
        default { error "Unexpected target command: $command" }
    }
}

proc reset {argument} {
    global mode memory state reset_count
    incr reset_count
    check {$argument eq "halt" && $reset_count == 1} "Unexpected reset or reset retry"
    set state halted
    dict set memory 0xE000EDF0 0x20000
    dict set memory 0xE000ED08 0
    if {$mode eq "reset_error"} { error "Injected partial reset failure" }
    if {$mode eq "false_hardware_halt"} { dict set memory 0xE000EDF0 0 }
}

proc resume {} {
    global mode memory state resume_count
    incr resume_count
    check {$resume_count <= 2} "Unbounded cleanup resume retry"
    if {$mode eq "resume_error_once" && $resume_count == 1} { error "Injected resume failure" }
    set state running
    dict set memory 0xE000EDF0 0
    if {$mode ne "app_timeout"} { dict set memory 0xE000ED08 0x08020000 }
    if {$mode eq "post_footer_mismatch"} { dict set memory 0x081FFF08 0 }
}

proc sleep {milliseconds} {
    global sleeps
    incr sleeps
    check {$milliseconds == 500 && $sleeps <= 60} "Unbounded startup wait"
}

proc adapter {command speed} {
    check {$command eq "speed" && $speed in {100 500}} "Unexpected adapter operation"
}

proc dump_image {path address bytes} {
    global mode dump_count state memory
    incr dump_count
    check {$path eq "mock-reset-readback-does-not-exist.bin" && $address == 0x08000000 && $bytes == 0x200000 && $dump_count == 1} "Unexpected flash-read scope"
    if {$mode eq "dump_error"} { error "Injected readback failure" }
    if {$mode eq "halt_during_dump"} { set state halted; dict set memory 0xE000EDF0 0x20000 }
}

set cases {normal identity_mismatch footer_mismatch already_halted temp_write_error reset_error wrong_pc wrong_msp false_hardware_halt resume_error_once early_halt app_timeout post_footer_mismatch dump_error halt_during_dump restore_error}
foreach case_name $cases {
    setup_mock $case_name
    set failed [catch {mower_reset_recovery_check mock-reset-readback-does-not-exist.bin} result]
    if {$case_name eq "normal"} {
        check {!$failed && $reset_count == 1 && $resume_count == 1 && $dump_count == 1} "Normal reset flow failed"
    } else {
        check {$failed} "Injected failure was silently accepted"
    }
    if {$case_name in {identity_mismatch footer_mismatch already_halted}} {
        check {$reset_count == 0 && [llength $writes] == 0} "Preflight failure caused a reset/write"
    } else {
        check {$reset_count <= 1 && $state eq "running"} "Cleanup left CPU halted or repeated reset"
        check {[dict get $memory 0xE0042004] == 0x20 && [dict get $memory 0xE0042008] == 0x01000000} "Debug/watchdog settings not restored"
        if {$case_name ne "restore_error"} {
            check {[dict get $memory 0xE000EDFC] == 0x01000000} "Vector catch not restored"
        }
    }
    echo "OFFLINE_RESET_TEST_PASS $case_name"
}
echo "OFFLINE_RESET_TESTS_PASSED_16"
shutdown
