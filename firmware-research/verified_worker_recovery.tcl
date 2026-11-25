# Derived from pinned ram_worker_pico_restore.tcl; only the immediate postboot
# dump is replaced by a separate stable-startup/image gate. Fixed6/23 recovery
# bytes are pinned to0ec500 by verified_worker_recovery_host.py. No automatic use.
# Emergency current-baseline restore, fixed sectors6/23 only. Never invoked by
# the observer automatically. Keep CPU held on any failure. No erase while busy.
# A separate host must pin baseline-full.bin and its two exact sector files.
source [find 440iq_owner_auth.tcl]

proc rr_flag {value} {
    if {$value ni {42405 46774}} {error "Only emergency service-park or verified normal-app flags allowed"}
    fw_halted;mower.cpu write_memory 0x20000000 16 [list $value]
    if {[lindex [mower.cpu read_memory 0x20000000 16 1] 0]!=$value} {error "Emergency flag readback differs"}
}
proc rr_outside {observed baseline} {
    if {[file size $observed]!=0x200000 || [file size $baseline]!=0x200000} {error "Exact2MiB files required"}
    foreach {offset count} {0 0x40000 0x60000 0x180000} {
        if {[fw_read $observed $offset $count] ne [fw_read $baseline $offset $count]} {error "Flash differs outside sectors6/23; stop before erasing"}
    }
}
proc mower_ram_worker_restore {artifacts run} {
    global fw_original_cr fw_original_freeze fw_original_demcr fw_reset_count fw_may_halt
    if {![file isdirectory $run] || [file exists [file join $run before.bin]]} {error "New recovery evidence directory required"}
    set baseline [file join $artifacts baseline-full.bin]
    if {[file size $baseline]!=0x200000} {error "Pinned full baseline required"}
    foreach {sector offset} {6 0x40000 23 0x1E0000} {
        set f [file join $artifacts [format "baseline-sector-%02d.bin" $sector]]
        if {[file size $f]!=0x20000 || [fw_read $f 0 0x20000] ne [fw_read $baseline $offset 0x20000]} {error "Recovery sector differs from baseline"}
    }
    # Check identity using registers/factory memory first; avoid flash-vector
    # reads while a preceding target operation might still be busy.
    foreach {address value} {0xE0042000 0x10006434 0xE000ED00 0x410FC241 0x40023C14 0x0FFFAAED 0x40023C18 0x0FFF0000} {
        if {[fw_word $address]!=$value} {error "Recovery identity/protection differs"}
    }
    if {[lindex [mower.cpu read_memory 0x1FFF7A22 16 1] 0]!=2048} {error "Wrong recovery flash size"}
    set current_cr [expr {0+[fw_word 0xE0042004]}];set current_freeze [expr {0+[fw_word 0xE0042008]}];set current_demcr [expr {0+[fw_word 0xE000EDFC]}]
    # Fixed values from the accepted owner-auth/inert runs. A failed observer
    # intentionally leaves temporary freeze/vector-catch settings; treating
    # those as original would leave reset catch armed after a successful repair.
    if {$current_cr ni {0 7} || $current_freeze ni {4096 6144} || $current_demcr ni {16777216 16777217}} {error "Unrecognized recovery debug state; inspect before changing it"}
    set fw_original_cr 0;set fw_original_freeze 4096;set fw_original_demcr 16777216
    echo [format "RAM_RECOVERY_ENTRY_DEBUG %08X %08X %08X" $current_cr $current_freeze $current_demcr]
    echo "RAM_RECOVERY_RESTORE_DEBUG_TARGET 00000000 00001000 01000000"
    set fw_reset_count 0;set fw_may_halt 0;set dirty 0;set writes 0
    set failed [catch {
        fw_temporary_debug;halt 500;fw_halted
        set idle 0
        for {set i 0} {$i<100} {incr i} {
            if {([fw_word 0x40023C0C]&0x10000)==0} {set idle 1;break}
            sleep 100
        }
        if {!$idle} {error "Flash remains busy; do not reset or erase"}
        fw_identity
        rr_flag 42405
        fw_reset_boot init
        if {[lindex [mower.cpu read_memory 0x20000000 16 1] 0]!=42405 || ([fw_word 0x40023C00]&0x600)!=0} {error "Safe reset-entry recovery context differs"}
        # Keep the reserved boot word outside the OpenOCD algorithm work area.
        mower.cpu configure -work-area-phys 0x20010000 -work-area-size 0x8000 -work-area-backup 1
        adapter speed 500
        fw_new_dump [file join $run before.bin] 0x08000000 0x200000
        rr_outside [file join $run before.bin] $baseline
        foreach {sector offset} {6 0x40000 23 0x1E0000} {
            set f [file join $artifacts [format "baseline-sector-%02d.bin" $sector]]
            if {[fw_read [file join $run before.bin] $offset 0x20000] eq [fw_read $f 0 0x20000]} {echo "RAM_RECOVERY_SECTOR_${sector}_ALREADY_EXACT";continue}
            fw_halted
            if {([fw_word 0x40023C0C]&0x10000)!=0} {error "Flash busy before recovery erase"}
            set dirty 1;incr writes
            if {$writes>2} {error "Recovery write budget exceeded"}
            echo "RAM_RECOVERY_ERASE_PROGRAM_SECTOR_$sector"
            echo [flash erase_sector 0 $sector $sector]
            echo [flash write_bank 0 $f $offset]
            fw_halted
            set observed [file join $run [format "sector-%02d.bin" $sector]]
            fw_new_dump $observed [expr {0x08000000+$offset}] 0x20000
            if {![fw_same $observed $f 0x20000]} {error "Recovery sector readback differs"}
        }
        fw_new_dump [file join $run restored-before-boot.bin] 0x08000000 0x200000
        if {![fw_same [file join $run restored-before-boot.bin] $baseline 0x200000]} {error "Complete recovery image differs; keep held"}
        echo "RAM_RECOVERY_COMPLETE_BASELINE_EXACT_BEFORE_BOOT"
        rr_flag 46774
        fw_reset_boot halt;cortex_m vector_catch none;resume
        set started 0
        for {set i 0} {$i<60} {incr i} {
            mower.cpu arp_poll
            if {([fw_word 0xE000EDF0]&0x20000)!=0} {error "Recovered app halted"}
            if {[fw_word 0xE000ED08]==0x08020000} {set started 1;break}
            sleep 500
        }
        if {!$started} {error "Recovered app did not start within30 seconds"}
        set dirty 0
        echo "RAM_RECOVERY_INITIAL_APP_SEEN_POSTBOOT_IMAGE_PROOF_PENDING"
        mower.cpu configure -work-area-phys 0x20000000 -work-area-size 0x8000 -work-area-backup 1
    } reason]
    if {$failed} {
        # Do not apply the inert-test B6B6 failure policy to possibly dirty flash.
        catch {halt 500;fw_halted;fw_temporary_debug}
        echo "RAM_RECOVERY_STOPPED_KEEP_POWER_AND_PICO_CONNECTED dirty=$dirty"
        error $reason
    }
    if {[catch {
        foreach {address value} [list 0xE000EDFC $fw_original_demcr 0xE0042008 $fw_original_freeze 0xE0042004 $fw_original_cr] {
            mower.cpu write_memory $address 32 [list $value]
            if {[fw_word $address]!=$value} {error "Recovery debug cleanup differs"}
        }
        adapter speed 100
    } cleanup]} {
        catch {halt 500;fw_halted;fw_temporary_debug}
        echo "RAM_RECOVERY_STOPPED_KEEP_POWER_AND_PICO_CONNECTED";error $cleanup
    }
    echo "RAM_RECOVERY_NATIVE_COMPLETE_POSTBOOT_AND_STAGE_CLEAR_PENDING"
}
