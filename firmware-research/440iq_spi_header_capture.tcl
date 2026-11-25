# Read-only SPI-header capture through the unchanged bootloader.
# No erase, programming, installer staging, payload load or payload execution.
# Reuses identity/reset/debug helpers only; never calls fw_phase.
source [find 440iq_owner_auth.tcl]

proc hc_flag {value} {
    if {$value ni {0 46774}} { error "Only loader0 or normal-appB6B6 RAM flags allowed" }
    fw_halted
    mower.cpu write_memory 0x20000000 16 [list $value]
    if {[lindex [mower.cpu read_memory 0x20000000 16 1] 0] != $value} {
        error "RAM boot flag readback differs"
    }
}

proc hc_breakpoint_halt {expected} {
    wait_halt 5000
    fw_halted
    set registers [mower.cpu get_reg -force {pc msp r0}]
    set status [capture {poll}]
    echo "HEADER_CAPTURE_HALT_STATUS $status"
    if {([dict get $registers pc] & 0xFFFFFFFE) != $expected ||
        ![string match "*due to breakpoint*" $status]} {
        error "Expected hardware-breakpoint halt was not confirmed"
    }
    return $registers
}

proc mower_spi_header_capture {run} {
    global fw_original_cr fw_original_freeze fw_original_demcr fw_reset_count fw_may_halt
    if {![file isdirectory $run] || [file exists [file join $run spi-header.bin]]} {
        error "New private evidence directory required"
    }
    fw_identity
    foreach {address expected} {0x0801CCBC 0xB570 0x0801CE1C 0x4680} {
        if {[lindex [mower.cpu read_memory $address 16 1] 0] != $expected} {
            error "Pinned bootloader breakpoint instruction differs"
        }
    }
    set fw_original_cr [fw_word 0xE0042004]
    set fw_original_freeze [fw_word 0xE0042008]
    set fw_original_demcr [fw_word 0xE000EDFC]
    echo [format "HEADER_CAPTURE_ORIGINAL_DEBUG_VALUES %08X %08X %08X" $fw_original_cr $fw_original_freeze $fw_original_demcr]
    set fw_reset_count 0; set fw_may_halt 0
    set breakpoints {}
    set failed [catch {
        fw_temporary_debug
        fw_reset_boot init
        hc_flag 46774
        # The original reset policy intentionally resets twice to test both
        # watchdogs. Keep installer bypass set until those tests finish and the
        # selector entry is held, before it reads the RAM boot flag.
        cortex_m vector_catch none
        bp 0x0801CCBC 2 hw
        lappend breakpoints 0x0801CCBC
        echo "HEADER_CAPTURE_POST_SELF_TEST_SELECTOR_GUARD"
        resume
        hc_breakpoint_halt 0x0801CCBC
        if {[lindex [mower.cpu read_memory 0x20000000 16 1] 0] != 46774} {
            error "Installer bypass changed before guarded selector entry"
        }
        echo [format "HEADER_CAPTURE_POST_SELF_TEST_RCC_CSR_%08X" [fw_word 0x40023874]]
        rbp 0x0801CCBC
        set breakpoints {}
        echo "HEADER_CAPTURE_HARDWARE_BREAKPOINT_PROVEN"
        fw_temporary_debug
        # Stop at the first SPI-read return, before header validation, any body
        # read, SDRAM load, or branch to a stored installer.
        bp 0x0801CE1C 2 hw
        lappend breakpoints 0x0801CE1C
        cortex_m vector_catch reset
        hc_flag 0
        resume
        set registers [hc_breakpoint_halt 0x0801CE1C]
        set read_result [expr {0 + [dict get $registers r0]}]
        if {$read_result ni {0 1}} { error "Unexpected native SPI-read result" }
        echo "HEADER_CAPTURE_SPI_READ_RESULT_$read_result"
        fw_new_dump [file join $run spi-header.bin] 0x200178AC 24
        echo "HEADER_CAPTURE_BYTES_SAVED_BEFORE_PAYLOAD"
        rbp 0x0801CE1C
        set breakpoints {}
        hc_flag 46774
        fw_reset_boot halt
        cortex_m vector_catch none
        resume
        set fw_may_halt 0
        set started 0
        for {set i 0} {$i < 60} {incr i} {
            mower.cpu arp_poll
            if {([fw_word 0xE000EDF0] & 0x20000) != 0} { error "Application halted on return" }
            if {[fw_word 0xE000ED08] == 0x08020000} { set started 1; break }
            sleep 500
        }
        if {!$started} { error "Application did not return within30 seconds" }
        echo "HEADER_CAPTURE_NORMAL_APPLICATION_RESUMED"
    } reason]
    foreach address $breakpoints {
        if {[catch {rbp $address} cleanup_reason]} { set failed 1; echo "HEADER_CAPTURE_BP_CLEANUP_FAILED $cleanup_reason" }
    }
    if {$failed} {
        catch {halt 500; fw_halted; fw_temporary_debug; hc_flag 46774}
        echo "HEADER_CAPTURE_STOPPED_KEEP_POWER_AND_PICO_CONNECTED"
        error "Read-only capture stopped for inspection: $reason"
    }
    if {[catch {
        foreach {address original} [list 0xE000EDFC $fw_original_demcr 0xE0042008 $fw_original_freeze 0xE0042004 $fw_original_cr] {
            mower.cpu write_memory $address 32 [list $original]
            if {[fw_word $address] != $original} { error "Header capture debug cleanup differs" }
        }
    } cleanup_reason]} {
        catch {halt 500; fw_halted; fw_temporary_debug; hc_flag 46774}
        echo "HEADER_CAPTURE_STOPPED_KEEP_POWER_AND_PICO_CONNECTED"
        error "Header capture debug cleanup failed: $cleanup_reason"
    }
    adapter speed 100
    echo "HEADER_CAPTURE_DEBUG_SETTINGS_RESTORED"
    echo "HEADER_CAPTURE_OPERATION_COMPLETE"
}
