# Observer for one wireless normal-restart -> staged inert RAM-entry cycle.
# No reset command or payload injection. Only debug settings and the fixed
# inert release word are written; on failure hold with normal-app boot flag.
source [find 440iq_spi_header_capture.tcl]
proc mower_inert_handoff {run} {
    global fw_original_cr fw_original_freeze fw_original_demcr
    foreach name {expected-payload.bin expected-entered.bin expected-flash.bin} {
        if {![file exists [file join $run $name]]} {error "Prepared expected bytes missing"}
    }
    if {[file exists [file join $run observer-ready]]} {error "New observer directory required"}
    fw_identity
    foreach {address expected} {0x0801CF76 0x0004 0x0801CFA8 0x47C0} {
        if {[lindex [mower.cpu read_memory $address 16 1] 0] != $expected} {error "Pinned handoff instruction differs"}
    }
    if {[fw_word 0xE000ED08] != 0x08020000 || ([fw_word 0xE000EDF0]&0x20000)!=0} {error "Running application required"}
    set fw_original_cr [fw_word 0xE0042004];set fw_original_freeze [fw_word 0xE0042008];set fw_original_demcr [fw_word 0xE000EDFC]
    echo [format "INERT_ORIGINAL_DEBUG %08X %08X %08X" $fw_original_cr $fw_original_freeze $fw_original_demcr]
    set breakpoints {}
    set failed [catch {
        fw_temporary_debug;cortex_m vector_catch none
        bp 0x0801CF76 2 hw;lappend breakpoints 0x0801CF76
        set channel [open [file join $run observer-ready] w];puts $channel "READY_FOR_ONE_WIRELESS_RESTART";close $channel
        echo "INERT_OBSERVER_ARMED_NO_PICO_RESET"
        wait_halt 45000
        set registers [hc_breakpoint_halt 0x0801CF76]
        if {[dict get $registers r0]!=1 || [lindex [mower.cpu read_memory 0x20000000 16 1] 0]!=0} {error "Wireless restart did not reach native staged body check"}
        set stack [dict get $registers msp]
        if {$stack<0x10000000 || $stack+24>0x10000810} {error "Unexpected native loader stack"}
        set fields [mower.cpu read_memory $stack 32 6]
        if {[llength $fields]!=6 || [lindex $fields 0]!=1 || [lindex $fields 1]!=135168 ||
            [lindex $fields 2]!=17228927 || [lindex $fields 3]!=0 || [lindex $fields 4]!=24 || [lindex $fields 5]!=405} {error "Native header differs from verified inert stage"}
        fw_new_dump [file join $run before-handoff.bin] 0xC0000000 135168
        if {![fw_same [file join $run before-handoff.bin] [file join $run expected-payload.bin] 135168]} {error "Loaded package differs before execution"}
        echo "INERT_NATIVE_STAGE_FULL_BYTES_EXACT"
        rbp 0x0801CF76;set breakpoints {}
        bp 0x0801CFA8 2 hw;lappend breakpoints 0x0801CFA8
        resume;hc_breakpoint_halt 0x0801CFA8
        set entry [mower.cpu get_reg -force {msp r8 primask}]
        if {[dict get $entry msp]!=0x2004F000 || [dict get $entry r8]!=0x20000009 || [dict get $entry primask]!=1 ||
            [fw_word 0x20000100]!=0 || [fw_word 0x20000104]!=0} {error "Exact inert entry context not established"}
        echo "INERT_NATIVE_ENTRY_CONTEXT_VERIFIED"
        rbp 0x0801CFA8;set breakpoints {}
        resume;sleep 100;halt 500;fw_halted
        set parked [mower.cpu get_reg -force {pc msp primask}]
        set pc [expr {[dict get $parked pc]&0xFFFFFFFE}]
        if {$pc<0x20000040 || $pc>=0x2000004E || [dict get $parked msp]!=0x2004F000 || [dict get $parked primask]!=1 ||
            [fw_word 0x20000100]!=0x434F4458 || [fw_word 0x20000104]!=0 ||
            [lindex [mower.cpu read_memory 0x20000000 16 1] 0]!=46774} {error "Inert marker/park/normal-boot flag not observed"}
        fw_new_dump [file join $run entered-ram.bin] 0x20000000 135168
        if {![fw_same [file join $run entered-ram.bin] [file join $run expected-entered.bin] 135168]} {error "Execution RAM has unexpected changes"}
        echo "INERT_ENTRY_MARKER_AND_COMPLETE_RAM_VERIFIED"
        cortex_m vector_catch reset
        mower.cpu write_memory 0x20000104 32 {1}
        if {[fw_word 0x20000104]!=1} {error "Inert release readback differs"}
        echo "INERT_RELEASE_SET_ONCE"
        resume
        hc_breakpoint_halt 0x0801F164
        set reset_regs [mower.cpu get_reg -force {msp}]
        if {[dict get $reset_regs msp]!=0x10000810 || [lindex [mower.cpu read_memory 0x20000000 16 1] 0]!=46774 ||
            ([fw_word 0x40023874]&0x10000000)==0} {error "Worker normal-reset context not established"}
        echo "INERT_WORKER_SOFTWARE_RESET_AND_RETAINED_FLAG_VERIFIED"
        cortex_m vector_catch none;resume
        set started 0
        for {set i 0} {$i<60} {incr i} {
            mower.cpu arp_poll
            if {([fw_word 0xE000EDF0]&0x20000)!=0} {error "Application halted after worker reset"}
            if {[fw_word 0xE000ED08]==0x08020000} {set started 1;break}
            sleep 500
        }
        if {!$started} {error "Application did not resume within30 seconds"}
        echo "INERT_NORMAL_APPLICATION_RESUMED"
        adapter speed 500
        fw_new_dump [file join $run flash-after.bin] 0x08000000 0x200000
        if {![fw_same [file join $run flash-after.bin] [file join $run expected-flash.bin] 0x200000]} {error "Internal flash differs after inert execution"}
        echo "INERT_COMPLETE_INTERNAL_FLASH_UNCHANGED"
    } reason]
    foreach address $breakpoints {if {[catch {rbp $address} cleanup]} {set failed 1}}
    if {$failed} {
        catch {halt 500;fw_halted;fw_temporary_debug;hc_flag 46774}
        echo "INERT_STOPPED_KEEP_POWER_AND_PICO_CONNECTED";error $reason
    }
    if {[catch {
        foreach {address value} [list 0xE000EDFC $fw_original_demcr 0xE0042008 $fw_original_freeze 0xE0042004 $fw_original_cr] {
            mower.cpu write_memory $address 32 [list $value]
            if {[fw_word $address]!=$value} {error "Inert observer debug cleanup differs"}
        }
        adapter speed 100
    } cleanup]} {
        catch {halt 500;fw_halted;fw_temporary_debug;hc_flag 46774}
        echo "INERT_STOPPED_KEEP_POWER_AND_PICO_CONNECTED";error $cleanup
    }
    echo "INERT_OBSERVER_DEBUG_RESTORED_OPERATION_COMPLETE"
}
