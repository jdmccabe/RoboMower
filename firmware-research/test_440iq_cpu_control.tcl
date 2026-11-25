# Offline Jim Tcl fault-injection tests. Run with noinit, without any adapter config.
source [find 440iq_cpu_control_check.tcl]

proc check {condition message} {
    if {![uplevel 1 [list expr $condition]]} { error $message }
}

proc setup_mock {case_name} {
    global mode memory state writes halt_count resume_count
    set mode $case_name
    set memory [dict create \
        0xE0042000 0x10006434 0xE000ED00 0x410FC241 \
        0x1FFF7A22 2048 0x40023C14 0x0FFFAAED 0x40023C18 0x0FFF0000 \
        0x08000000 0x10000810 0x08000004 0x0801F165 \
        0xE0042004 0x20 0xE0042008 0x01000000 0xE000EDF0 0]
    if {$mode eq "identity_mismatch"} { dict set memory 0xE0042000 0 }
    set state running
    set writes {}
    set halt_count 0
    set resume_count 0
}

proc mower.cpu {args} {
    global mode memory state writes
    set command [lindex $args 0]
    switch -- $command {
        read_memory { return [list [dict get $memory [lindex $args 1]]] }
        write_memory {
            set address [lindex $args 1]
            set value [lindex [lindex $args 3] 0]
            check {$address in {0xE0042004 0xE0042008}} "Unexpected memory-write address"
            check {[lindex $args 2] == 32 && [llength [lindex $args 3]] == 1} "Unexpected write width/count"
            lappend writes [list $address $value]
            if {$mode eq "restore_error" && $address eq "0xE0042004" && $value == 0x20} {
                error "Injected restore failure"
            }
            dict set memory $address $value
            return
        }
        curstate { return $state }
        arp_poll { return }
        default { error "Unexpected target command: $command" }
    }
}

proc flash {command number args} {
    global mode
    check {$command in {probe info} && $number == 0} "Unexpected flash command"
    if {$command eq "info"} { check {$args eq "sectors"} "Expected sector inventory" }
    if {$mode eq "probe_error"} { error "Injected probe failure" }
}

proc halt {timeout} {
    global mode memory state halt_count
    incr halt_count
    check {$timeout == 500 && $halt_count == 1} "Unexpected halt count/timeout"
    if {$mode eq "halt_error"} { error "Injected halt failure" }
    if {$mode eq "false_halt"} { return }
    set state halted
    dict set memory 0xE000EDF0 0x20000
}

proc resume {} {
    global mode memory state resume_count
    incr resume_count
    if {$mode eq "resume_error_once" && $resume_count == 1} { error "Injected resume failure" }
    check {$resume_count <= 2} "Unbounded resume retry"
    set state running
    dict set memory 0xE000EDF0 0
}

foreach case_name {normal identity_mismatch probe_error halt_error false_halt resume_error_once restore_error} {
    setup_mock $case_name
    set failed [catch {mower_cpu_control_check} result]
    if {$case_name eq "normal"} {
        check {!$failed && $halt_count == 1 && $resume_count == 1} "Normal control flow failed"
    } else {
        check {$failed} "Injected failure was silently accepted"
    }
    if {$case_name in {identity_mismatch probe_error}} {
        check {[llength $writes] == 0 && $halt_count == 0} "Preflight failure caused writes/halt"
    } else {
        check {$state eq "running"} "Cleanup left CPU halted"
        check {[dict get $memory 0xE0042008] == 0x01000000} "Watchdog freeze was not restored"
        if {$case_name ne "restore_error"} {
            check {[dict get $memory 0xE0042004] == 0x20} "Debug mode was not restored"
        }
    }
    echo "OFFLINE_TEST_PASS $case_name"
}
echo "OFFLINE_CPU_CONTROL_TESTS_PASSED_7"
shutdown
