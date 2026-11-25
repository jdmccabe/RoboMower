# Live halt/resume check passed. No reset, flash erase/write or protection change.
# Requires 440iq_cortex_m_staged.cfg, powered/stopped mower, and motors unplugged.
# Cortex-M initialization itself enables hardware debug and configures debug units.
# Power cycling after this experiment clears those volatile debug settings.

proc mower_cpu_word {address width} {
    return [lindex [mower.cpu read_memory $address $width 1] 0]
}

proc mower_cpu_control_check {} {
    foreach {label address width expected} {
        DBGMCU_IDCODE 0xE0042000 32 0x10006434
        CPUID 0xE000ED00 32 0x410FC241
        FLASH_SIZE_KIB 0x1FFF7A22 16 2048
        FLASH_OPTCR 0x40023C14 32 0x0FFFAAED
        FLASH_OPTCR1 0x40023C18 32 0x0FFF0000
        INITIAL_SP 0x08000000 32 0x10000810
        RESET_VECTOR 0x08000004 32 0x0801F165
    } {
        set value [mower_cpu_word $address $width]
        echo [format "CPU_CHECK %s 0x%08X" $label $value]
        if {$value != $expected} { error "Unexpected identity/protection value; stopping" }
    }

    # These driver commands inspect flash geometry/protection, not flash contents.
    flash probe 0
    echo [flash info 0 sectors]

    set original_cr [mower_cpu_word 0xE0042004 32]
    set original_freeze [mower_cpu_word 0xE0042008 32]
    echo [format "ORIGINAL_DBGMCU_CR 0x%08X" $original_cr]
    echo [format "ORIGINAL_DBGMCU_APB1_FZ 0x%08X" $original_freeze]
    set halt_requested 0
    set failure [catch {
        # Keep debug available in low-power modes; freeze only MCU watchdogs on halt.
        mower.cpu write_memory 0xE0042004 32 [list [expr {$original_cr | 0x7}]]
        mower.cpu write_memory 0xE0042008 32 [list [expr {$original_freeze | 0x1800}]]
        if {[mower_cpu_word 0xE0042004 32] != ($original_cr | 0x7) ||
            [mower_cpu_word 0xE0042008 32] != ($original_freeze | 0x1800)} {
            error "Temporary debug settings did not read back"
        }
        set halt_requested 1
        halt 500
        if {[mower.cpu curstate] ne "halted" ||
            ([mower_cpu_word 0xE000EDF0 32] & 0x20000) == 0} {
            error "Hardware halt was not confirmed"
        }
        echo "HARDWARE_HALT_CONFIRMED"
        resume
        mower.cpu arp_poll
        if {[mower.cpu curstate] ne "running" ||
            ([mower_cpu_word 0xE000EDF0 32] & 0x20000) != 0} {
            error "Hardware resume was not confirmed"
        }
        set halt_requested 0
        echo "HARDWARE_RESUME_CONFIRMED"
    } reason]

    if {$halt_requested} {
        if {[catch {resume} cleanup_reason]} {
            echo "RESUME_CLEANUP_FAILED: $cleanup_reason"
            set failure 1
        }
    }
    foreach {address original} [list 0xE0042008 $original_freeze 0xE0042004 $original_cr] {
        if {[catch {
            mower.cpu write_memory $address 32 [list $original]
            if {[mower_cpu_word $address 32] != $original} {
                error "Debug-register restore mismatch"
            }
        } cleanup_reason]} {
            echo "REGISTER_CLEANUP_FAILED: $cleanup_reason"
            set failure 1
        }
    }
    if {$failure} { error "CPU-control check failed: $reason; review cleanup log" }
    echo "DEBUG_SETTINGS_RESTORED"
    echo "CPU_CONTROL_CHECK_COMPLETE_NO_FLASH_WRITE"
}
