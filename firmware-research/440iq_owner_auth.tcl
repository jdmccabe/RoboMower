# Derived from the validated first-write controller; original remains unchanged.
# Four-sector owner-auth candidate only: 5,6,21,23; original means accepted transport baseline. No automatic init/operation.
# Use owner_auth_host.py with pinned preparation and fresh owner readiness.
# Failed verification after erase holds the core for deliberate restoration.

proc fw_word {address} {
    return [lindex [mower.cpu read_memory $address 32 1] 0]
}

proc fw_read {path offset count} {
    set channel [open $path rb]
    set failed [catch {
        seek $channel $offset start
        set result [read $channel $count]
        if {[tell $channel] != $offset + $count} { error "Short binary-file read" }
    } reason]
    close $channel
    if {$failed} { error $reason }
    return $result
}

proc fw_same {observed expected bytes} {
    if {[file size $observed] != $bytes || [file size $expected] != $bytes} {
        error "Unexpected binary-file length"
    }
    return [expr {[fw_read $observed 0 $bytes] eq [fw_read $expected 0 $bytes]}]
}

proc fw_outside_unchanged {observed original} {
    if {[file size $observed] != 0x200000 || [file size $original] != 0x200000} {
        error "Unexpected full-image length"
    }
    foreach {offset bytes} {0 0x20000 0x60000 0x140000 0x1C0000 0x20000} {
        if {[fw_read $observed $offset $bytes] ne [fw_read $original $offset $bytes]} {
            error "Flash differs outside sectors 5/6/21/23; refusing any write"
        }
    }
}

proc fw_new_dump {path address bytes} {
    if {[file exists $path]} { error "Preserve existing evidence: $path" }
    dump_image $path $address $bytes
    if {[file size $path] != $bytes} { error "Incomplete flash readback" }
}

proc fw_identity {} {
    foreach {label address expected} {
        DBGMCU_IDCODE 0xE0042000 0x10006434
        CPUID 0xE000ED00 0x410FC241
        FLASH_OPTCR 0x40023C14 0x0FFFAAED
        FLASH_OPTCR1 0x40023C18 0x0FFF0000
        BOOT_SP 0x08000000 0x10000810
        BOOT_RESET 0x08000004 0x0801F165
        APP_SP 0x08020000 0x10000F10
        APP_RESET 0x08020004 0x081AE649
    } {
        set actual [fw_word $address]
        echo [format "WRITE_GATE %s 0x%08X" $label $actual]
        if {$actual != $expected} { error "Identity/protection mismatch; no protection change is permitted" }
    }
    if {[lindex [mower.cpu read_memory 0x1FFF7A22 16 1] 0] != 2048} {
        error "Unexpected factory flash size"
    }
    flash probe 0
    set banks [flash list]
    if {[llength $banks] != 1} { error "Expected one internal flash bank" }
    set bank [lindex $banks 0]
    if {[dict get $bank driver] ne "stm32f2x" || [dict get $bank base] != 0x08000000 ||
        [dict get $bank size] != 0x200000 || [dict get $bank target] ne "mower.cpu"} {
        error "Unexpected flash-bank configuration"
    }
    echo [flash info 0 sectors]
}

proc fw_temporary_debug {} {
    global fw_original_cr fw_original_freeze
    foreach {address value} [list 0xE0042004 [expr {$fw_original_cr | 7}] 0xE0042008 [expr {$fw_original_freeze | 0x1800}]] {
        mower.cpu write_memory $address 32 [list $value]
        if {[fw_word $address] != $value} { error "Temporary debug-setting readback failed" }
    }
}

proc fw_halted {} {
    mower.cpu arp_poll
    if {[mower.cpu curstate] ne "halted" || ([fw_word 0xE000EDF0] & 0x20000) == 0} {
        error "Real hardware halt not confirmed"
    }
}

proc fw_reset_boot {mode} {
    global fw_reset_count fw_may_halt
    if {$mode ni {init halt}} { error "Unexpected reset mode" }
    incr fw_reset_count
    if {$fw_reset_count > 4} { error "Reset budget exceeded" }
    set fw_may_halt 1
    echo "CONTROLLED_RESET $fw_reset_count $mode"
    reset $mode
    fw_halted
    set registers [mower.cpu get_reg -force {pc msp}]
    if {([dict get $registers pc] & 0xFFFFFFFE) != 0x0801F164 ||
        [dict get $registers msp] != 0x10000810} {
        error "Known bootloader entry was not intercepted"
    }
    fw_temporary_debug
    echo "KNOWN_BOOTLOADER_ENTRY_HELD"
}

proc fw_boot_and_read {artifacts run phase expected} {
    global fw_may_halt
    # All writes and their complete readback verification are finished first.
    fw_reset_boot halt
    resume
    mower.cpu arp_poll
    if {([fw_word 0xE000EDF0] & 0x20000) != 0} { error "Resume failed" }
    set fw_may_halt 0
    set started 0
    for {set i 0} {$i < 60} {incr i} {
        mower.cpu arp_poll
        if {([fw_word 0xE000EDF0] & 0x20000) != 0} {
            set fw_may_halt 1
            error "Application halted during startup"
        }
        if {[fw_word 0xE000ED08] == 0x08020000} { set started 1; break }
        sleep 500
    }
    if {!$started} { error "Application did not start within 30 seconds" }
    fw_temporary_debug
    echo "$phase APPLICATION_STARTED"
    set after_boot [file join $run "$phase-after-boot.bin"]
    fw_new_dump $after_boot 0x08000000 0x200000
    if {![fw_same $after_boot $expected 0x200000]} { error "Post-boot image changed unexpectedly" }
    echo "$phase POST_BOOT_IMAGE_EXACT"
}

proc fw_phase {artifacts run phase} {
    global fw_dirty fw_write_count
    if {$phase ni {candidate original}} { error "Unexpected phase" }
    set expected [file join $artifacts "$phase-full.bin"]
    set original [file join $artifacts original-full.bin]
    fw_reset_boot init
    if {([fw_word 0x40023C00] & 0x600) != 0} {
        error "Flash caches remain enabled at reset entry; stop before erasing"
    }
    adapter speed 500
    set before [file join $run "$phase-before.bin"]
    fw_new_dump $before 0x08000000 0x200000
    if {$phase eq "candidate"} {
        if {![fw_same $before $original 0x200000]} { error "Current flash is not the exact original" }
    } else {
        # Restoration can also recover an interrupted write within the four sectors.
        fw_outside_unchanged $before $original
    }
    foreach {sector offset} {5 0x20000 6 0x40000 21 0x1A0000 23 0x1E0000} {
        set sector_file [file join $artifacts [format "%s-sector-%02d.bin" $phase $sector]]
        if {[file size $sector_file] != 0x20000} { error "Unexpected sector file size" }
        if {[fw_read $before $offset 0x20000] eq [fw_read $sector_file 0 0x20000]} {
            echo "$phase SECTOR_$sector ALREADY_EXACT"
            continue
        }
        fw_halted
        set fw_dirty 1
        incr fw_write_count
        if {$fw_write_count > 8} { error "Sector-write budget exceeded" }
        echo "$phase ERASE_AND_WRITE_SECTOR $sector"
        echo [flash erase_sector 0 $sector $sector]
        echo [flash write_bank 0 $sector_file $offset]
        fw_halted
        set sector_readback [file join $run [format "%s-sector-%02d-readback.bin" $phase $sector]]
        fw_new_dump $sector_readback [expr {0x08000000 + $offset}] 0x20000
        if {![fw_same $sector_readback $sector_file 0x20000]} { error "Sector readback mismatch" }
    }
    set after [file join $run "$phase-before-boot.bin"]
    fw_new_dump $after 0x08000000 0x200000
    if {![fw_same $after $expected 0x200000]} { error "Full programmed-image mismatch; do not boot" }
    echo "$phase FULL_IMAGE_EXACT_BEFORE_BOOT"
    fw_boot_and_read $artifacts $run $phase $expected
    if {$phase eq "original"} { set fw_dirty 0 }
    echo "$phase PHASE_COMPLETE"
}

proc mower_owner_auth {artifacts run mode} {
    global fw_original_cr fw_original_freeze fw_original_demcr fw_dirty fw_may_halt fw_write_count fw_reset_count
    if {$mode ni {install cycle restore}} { error "Only install, cycle or restore is allowed" }
    if {![file isdirectory $run]} { error "Host must create a new evidence directory" }
    foreach name {original-full.bin candidate-full.bin} {
        if {[file size [file join $artifacts $name]] != 0x200000} { error "Missing exact full image" }
    }
    fw_identity
    set fw_original_cr [fw_word 0xE0042004]
    set fw_original_freeze [fw_word 0xE0042008]
    set fw_original_demcr [fw_word 0xE000EDFC]
    echo [format "ORIGINAL_DEBUG_VALUES %08X %08X %08X" $fw_original_cr $fw_original_freeze $fw_original_demcr]
    set fw_dirty [expr {$mode eq "restore"}]
    set fw_may_halt 0
    set fw_write_count 0
    set fw_reset_count 0
    set failed [catch {
        fw_temporary_debug
        if {$mode in {install cycle}} { fw_phase $artifacts $run candidate }
        if {$mode in {cycle restore}} {
            fw_phase $artifacts $run original
            echo "BASELINE_TRANSPORT_RESTORED_BYTE_FOR_BYTE"
        } else {
            set fw_dirty 0
            echo "OWNER_AUTH_CANDIDATE_INSTALLED_BYTE_FOR_BYTE"
        }
    } reason]
    if {$failed && $fw_dirty} {
        # Do not resume an erased/partly programmed or unverified application.
        catch {fw_temporary_debug}
        if {[catch {fw_halted}]} {
            if {[catch {halt 500; fw_halted} hold_reason]} { echo "HALT_CLEANUP_FAILED $hold_reason" }
        }
        echo "RESTORE_REQUIRED_KEEP_POWER_AND_PICO_CONNECTED"
        error "Write test stopped: $reason"
    }
    if {$fw_may_halt} {
        if {[catch {resume} cleanup_reason]} { set failed 1; echo "RESUME_CLEANUP_FAILED $cleanup_reason" }
    }
    foreach {address original} [list 0xE000EDFC $fw_original_demcr 0xE0042008 $fw_original_freeze 0xE0042004 $fw_original_cr] {
        if {[catch {
            mower.cpu write_memory $address 32 [list $original]
            if {[fw_word $address] != $original} { error "Debug restore mismatch" }
        } cleanup_reason]} { set failed 1; echo "DEBUG_CLEANUP_FAILED $cleanup_reason" }
    }
    catch {adapter speed 100}
    if {$failed} { error "Test stopped without a pending flash change: $reason" }
    echo "OWNER_AUTH_DEBUG_SETTINGS_RESTORED"
    echo "OWNER_AUTH_OPERATION_COMPLETE"
}
