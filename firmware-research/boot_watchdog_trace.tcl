# Diagnose startup only. Keep B6B6 throughout: no installer path or flash writes.
source [find 440iq_spi_header_capture.tcl]
proc mower_boot_watchdog_trace {} {
    global fw_original_cr fw_original_freeze fw_original_demcr fw_reset_count fw_may_halt
    fw_identity
    foreach {address expected} {0x08007564 0xB510 0x0801CCBC 0xB570} {
        if {[lindex [mower.cpu read_memory $address 16 1] 0] != $expected} {error "Boot policy instruction differs"}
    }
    set fw_original_cr [fw_word 0xE0042004]
    set fw_original_freeze [fw_word 0xE0042008]
    set fw_original_demcr [fw_word 0xE000EDFC]
    echo [format "WATCHDOG_TRACE_ORIGINAL_DEBUG %08X %08X %08X" $fw_original_cr $fw_original_freeze $fw_original_demcr]
    set fw_reset_count 0; set fw_may_halt 0; set breakpoints {}
    set failed [catch {
        fw_temporary_debug
        fw_reset_boot init
        hc_flag 46774
        cortex_m vector_catch none
        bp 0x08007564 2 hw; lappend breakpoints 0x08007564
        resume
        hc_breakpoint_halt 0x08007564
        set reset_flags [fw_word 0x40023874]
        echo [format "WATCHDOG_TRACE_POLICY_RCC_CSR_%08X" $reset_flags]
        if {($reset_flags & 0x10000000) == 0} {error "Expected software-reset flag missing"}
        if {[lindex [mower.cpu read_memory 0x20000000 16 1] 0] != 46774} {error "Normal-app flag changed before policy"}
        rbp 0x08007564; set breakpoints {}
        bp 0x0801CCBC 2 hw; lappend breakpoints 0x0801CCBC
        # Native policy performs watchdog self-tests. B6B6 and this selector
        # entry breakpoint keep every stored installer unreachable throughout.
        resume
        hc_breakpoint_halt 0x0801CCBC
        if {[lindex [mower.cpu read_memory 0x20000000 16 1] 0] != 46774} {error "Normal-app flag changed during startup"}
        echo [format "WATCHDOG_TRACE_SELECTOR_RCC_CSR_%08X" [fw_word 0x40023874]]
        echo "WATCHDOG_TRACE_SELF_TEST_FINISHED_BEFORE_INSTALLER_SELECTION"
        rbp 0x0801CCBC; set breakpoints {}
        resume
        set started 0
        for {set i 0} {$i < 60} {incr i} {
            mower.cpu arp_poll
            if {([fw_word 0xE000EDF0] & 0x20000) != 0} {error "Application halted after startup trace"}
            if {[fw_word 0xE000ED08] == 0x08020000} {set started 1; break}
            sleep 500
        }
        if {!$started} {error "Application did not return within30 seconds"}
    } reason]
    foreach address $breakpoints {if {[catch {rbp $address} cleanup]} {set failed 1}}
    if {$failed} {
        catch {halt 500; fw_halted; fw_temporary_debug; hc_flag 46774}
        echo "WATCHDOG_TRACE_STOPPED_KEEP_POWER_AND_PICO_CONNECTED"
        error $reason
    }
    if {[catch {
        foreach {address value} [list 0xE000EDFC $fw_original_demcr 0xE0042008 $fw_original_freeze 0xE0042004 $fw_original_cr] {
            mower.cpu write_memory $address 32 [list $value]
            if {[fw_word $address] != $value} {error "Startup trace debug cleanup differs"}
        }
    } cleanup]} {
        catch {halt 500; fw_halted; fw_temporary_debug; hc_flag 46774}
        echo "WATCHDOG_TRACE_STOPPED_KEEP_POWER_AND_PICO_CONNECTED"
        error $cleanup
    }
    echo "WATCHDOG_TRACE_NORMAL_APP_AND_DEBUG_RESTORED_NO_INSTALLER_ACCESS"
}
