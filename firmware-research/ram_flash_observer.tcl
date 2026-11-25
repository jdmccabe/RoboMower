# Observer for the first fixed sector6/23 RAM worker. It neither stages nor
# programs nor resets. The host must arm it BEFORE native staging. On any
# failure hold without changing the boot word; incomplete flash is never
# forced into the normal-app path or automatically restored/retried.
source [find 440iq_spi_header_capture.tcl]

proc mower_ram_flash_observer {run} {
    global fw_original_cr fw_original_freeze fw_original_demcr
    foreach {name bytes} {expected-before.bin 0x200000 expected-after.bin 0x200000 expected-worker.bin 266240 expected-header.bin 24} {
        if {![file exists [file join $run $name]] || [file size [file join $run $name]]!=$bytes} {error "Prepared observer images missing"}
    }
    if {[file exists [file join $run observer-ready]]} {error "New observer directory required"}
    fw_identity
    foreach {address expected} {0x0801CF76 0x0004 0x0801CFA8 0x47C0} {
        if {[lindex [mower.cpu read_memory $address 16 1] 0]!=$expected} {error "Pinned ROM handoff instruction differs"}
    }
    if {[fw_word 0xE000ED08]!=0x08020000 || ([fw_word 0xE000EDF0]&0x20000)!=0} {error "Running pre-update application required"}
    set fw_original_cr [fw_word 0xE0042004];set fw_original_freeze [fw_word 0xE0042008];set fw_original_demcr [fw_word 0xE000EDFC]
    if {$fw_original_cr!=0 || $fw_original_freeze!=0x1000 || $fw_original_demcr!=0x01000000} {error "Observer debug state differs from prepared recovery baseline"}
    echo [format "RAM_FLASH_ORIGINAL_DEBUG %08X %08X %08X" $fw_original_cr $fw_original_freeze $fw_original_demcr]
    set channel [open [file join $run original-debug.txt] w]
    puts $channel [format "%08X %08X %08X" $fw_original_cr $fw_original_freeze $fw_original_demcr];close $channel
    set breakpoints {};set execution_started 0
    set failed [catch {
        fw_temporary_debug;adapter speed 500
        fw_new_dump [file join $run flash-before.bin] 0x08000000 0x200000
        if {![fw_same [file join $run flash-before.bin] [file join $run expected-before.bin] 0x200000]} {error "Current full image differs; no stage permission"}
        echo "RAM_FLASH_PREIMAGE_EXACT_BEFORE_STAGING"
        cortex_m vector_catch none
        bp 0x0801CF76 2 hw;lappend breakpoints 0x0801CF76
        set channel [open [file join $run observer-ready] w];puts $channel "READY_FOR_ONE_SIGNED_STAGE_AND_RESTART";close $channel
        echo "RAM_FLASH_OBSERVER_ARMED_BEFORE_STAGING"
        # Native staging may take up to90s; observe before it begins.
        wait_halt 120000
        set body [hc_breakpoint_halt 0x0801CF76]
        if {[dict get $body r0]!=1 || [lindex [mower.cpu read_memory 0x20000000 16 1] 0]!=0} {error "Native staged-body verification did not complete"}
        set stack [dict get $body msp]
        if {$stack<0x10000000 || $stack+24>0x10000810} {error "Unexpected native header stack"}
        fw_new_dump [file join $run native-header.bin] $stack 24
        if {![fw_same [file join $run native-header.bin] [file join $run expected-header.bin] 24]} {error "Loaded worker metadata differs"}
        rbp 0x0801CF76;set breakpoints {}
        bp 0x0801CFA8 2 hw;lappend breakpoints 0x0801CFA8
        resume;hc_breakpoint_halt 0x0801CFA8
        set entry [mower.cpu get_reg -force {msp r8 primask}]
        if {[dict get $entry msp]!=0x2004F000 || [dict get $entry r8]!=0x20000009 || [dict get $entry primask]!=1} {error "Worker entry context differs"}
        fw_new_dump [file join $run worker-before-entry.bin] 0x20000000 266240
        if {![fw_same [file join $run worker-before-entry.bin] [file join $run expected-worker.bin] 266240]} {error "Every worker byte must match before execution"}
        echo "RAM_FLASH_COMPLETE_WORKER_EXACT_BEFORE_EXECUTION"
        set permitted 0
        for {set i 0} {$i<100} {incr i} {
            if {[file exists [file join $run permit-worker-execution]]} {set permitted 1;break}
            sleep 100
        }
        if {!$permitted} {error "Host stage/restart permission missing; no worker execution"}
        rbp 0x0801CFA8;set breakpoints {}
        cortex_m vector_catch reset
        set execution_started 1
        echo "RAM_FLASH_WORKER_EXECUTION_STARTED"
        resume
        wait_halt 45000
        hc_breakpoint_halt 0x0801F164
        set reset [mower.cpu get_reg -force {msp}]
        set status [mower.cpu read_memory 0x20000800 32 4]
        echo "RAM_FLASH_STATUS_AT_RESET $status"
        if {[dict get $reset msp]!=0x10000810 || [lindex $status 0]!=10 || [lindex $status 1]!=0 ||
            [lindex [mower.cpu read_memory 0x20000000 16 1] 0]!=46774 ||
            ([fw_word 0x40023874]&0x10000000)==0 || ([fw_word 0x40023C0C]&0x10000)!=0 ||
            ([fw_word 0x40023C10]&0x80000000)==0} {error "Verified completion/normal-reset state not established; keep held"}
        fw_new_dump [file join $run flash-before-boot.bin] 0x08000000 0x200000
        if {![fw_same [file join $run flash-before-boot.bin] [file join $run expected-after.bin] 0x200000]} {error "Full programmed image differs; do not boot"}
        echo "RAM_FLASH_COMPLETE_TARGET_EXACT_BEFORE_BOOT"
        cortex_m vector_catch none;resume
        set started 0
        for {set i 0} {$i<60} {incr i} {
            mower.cpu arp_poll
            if {([fw_word 0xE000EDF0]&0x20000)!=0} {error "Updated app halted"}
            if {[fw_word 0xE000ED08]==0x08020000} {set started 1;break}
            sleep 500
        }
        if {!$started} {error "Updated app did not start within30 seconds"}
        fw_new_dump [file join $run flash-after-boot.bin] 0x08000000 0x200000
        if {![fw_same [file join $run flash-after-boot.bin] [file join $run expected-after.bin] 0x200000]} {error "Full post-boot image differs"}
        echo "RAM_FLASH_NORMAL_APP_AND_COMPLETE_POST_BOOT_IMAGE_VERIFIED"
    } reason]
    foreach address $breakpoints {if {[catch {rbp $address} cleanup]} {set failed 1}}
    if {$failed} {
        catch {halt 500;fw_halted;fw_temporary_debug}
        echo "RAM_FLASH_STOPPED_KEEP_POWER_AND_PICO_CONNECTED execution_started=$execution_started"
        echo "RAM_FLASH_NO_AUTOMATIC_RESET_RETRY_RESTORE_OR_BOOT_FLAG_CHANGE"
        error $reason
    }
    if {[catch {
        foreach {address value} [list 0xE000EDFC $fw_original_demcr 0xE0042008 $fw_original_freeze 0xE0042004 $fw_original_cr] {
            mower.cpu write_memory $address 32 [list $value]
            if {[fw_word $address]!=$value} {error "Flash observer debug cleanup differs"}
        }
        adapter speed 100
    } cleanup]} {
        catch {halt 500;fw_halted;fw_temporary_debug}
        echo "RAM_FLASH_STOPPED_KEEP_POWER_AND_PICO_CONNECTED";error $cleanup
    }
    echo "RAM_FLASH_OBSERVER_DEBUG_RESTORED_OPERATION_COMPLETE"
}
