# Controlled SYSRESETREQ test on the owner's unchanged STM32F469 firmware.
# Load with 440iq_cortex_m_staged.cfg. Call only after power/motor confirmation.
# One reset only. No flash programming, erase, option-byte or protection command.
# The only explicit memory writes are volatile debug/watchdog register settings.

proc mower_reset_word {address width} {
    return [lindex [mower.cpu read_memory $address $width 1] 0]
}

proc mower_reset_assert {label address width expected} {
    set value [mower_reset_word $address $width]
    echo [format "RESET_CHECK %s 0x%08X" $label $value]
    if {$value != $expected} { error "Unexpected $label; reset test stopped" }
}

proc mower_reset_identity {} {
    foreach {label address width expected} {
        DBGMCU_IDCODE 0xE0042000 32 0x10006434
        CPUID 0xE000ED00 32 0x410FC241
        FLASH_SIZE_KIB 0x1FFF7A22 16 2048
        FLASH_OPTCR 0x40023C14 32 0x0FFFAAED
        FLASH_OPTCR1 0x40023C18 32 0x0FFF0000
        BOOT_SP 0x08000000 32 0x10000810
        BOOT_RESET_VECTOR 0x08000004 32 0x0801F165
        APP_SP 0x08020000 32 0x10000F10
        APP_RESET_VECTOR 0x08020004 32 0x081AE649
        FOOTER_FORMAT 0x081FFF00 32 1
        FOOTER_LENGTH 0x081FFF04 32 0x18F17E
        FOOTER_APP_SUM 0x081FFF08 32 0x0A3E1CEC
        FOOTER_HEADER_SUM 0x081FFF0C 32 0x2D8
    } {
        mower_reset_assert $label $address $width $expected
    }
}

proc mower_reset_recovery_check {readback_file} {
    if {[file exists $readback_file]} { error "Preserve existing readback evidence" }
    mower_reset_identity
    mower_reset_assert APPLICATION_VTOR 0xE000ED08 32 0x08020000
    if {([mower_reset_word 0xE000EDF0 32] & 0x20000) != 0} {
        error "Processor already halted; do not reset an unexpected state"
    }
    set original_cr [mower_reset_word 0xE0042004 32]
    set original_freeze [mower_reset_word 0xE0042008 32]
    set original_demcr [mower_reset_word 0xE000EDFC 32]
    echo [format "ORIGINAL_DBGMCU_CR 0x%08X" $original_cr]
    echo [format "ORIGINAL_DBGMCU_APB1_FZ 0x%08X" $original_freeze]
    echo [format "ORIGINAL_DEMCR_AFTER_ATTACH 0x%08X" $original_demcr]

    set may_be_halted 0
    set failed [catch {
        mower.cpu write_memory 0xE0042004 32 [list [expr {$original_cr | 0x7}]]
        mower.cpu write_memory 0xE0042008 32 [list [expr {$original_freeze | 0x1800}]]
        mower_reset_assert TEMP_DEBUG_CR 0xE0042004 32 [expr {$original_cr | 0x7}]
        mower_reset_assert TEMP_WATCHDOG_FREEZE 0xE0042008 32 [expr {$original_freeze | 0x1800}]
        mower.cpu arp_poll
        set may_be_halted 1
        echo "REQUESTING_ONE_SYSRESETREQ_HALT"
        reset halt
        mower.cpu arp_poll
        if {[mower.cpu curstate] ne "halted" ||
            ([mower_reset_word 0xE000EDF0 32] & 0x20000) == 0} {
            error "Hardware reset halt was not confirmed"
        }
        set registers [mower.cpu get_reg -force {pc msp}]
        set pc [dict get $registers pc]
        set msp [dict get $registers msp]
        echo [format "RESET_HALT_PC 0x%08X" $pc]
        echo [format "RESET_HALT_MSP 0x%08X" $msp]
        if {($pc & 0xFFFFFFFE) != 0x0801F164 || $msp != 0x10000810} {
            error "Did not catch the known bootloader entry before startup"
        }
        echo "BOOTLOADER_ENTRY_RECOVERED_BEFORE_STARTUP"
        resume
        mower.cpu arp_poll
        if {([mower_reset_word 0xE000EDF0 32] & 0x20000) != 0} {
            error "Hardware resume was not confirmed"
        }
        set may_be_halted 0
        set app_seen 0
        for {set poll_count 0} {$poll_count < 60} {incr poll_count} {
            mower.cpu arp_poll
            if {([mower_reset_word 0xE000EDF0 32] & 0x20000) != 0} {
                set may_be_halted 1
                error "Processor halted again during application startup"
            }
            if {[mower_reset_word 0xE000ED08 32] == 0x08020000} {
                set app_seen 1
                break
            }
            sleep 500
        }
        if {!$app_seen} { error "Application vector table not observed within 30 seconds" }
        echo "APPLICATION_VECTOR_TABLE_RESTORED"
        mower_reset_identity
        adapter speed 500
        dump_image $readback_file 0x08000000 0x200000
        echo "POST_RESET_FULL_FLASH_READ_COMPLETE"
        mower.cpu arp_poll
        if {([mower_reset_word 0xE000EDF0 32] & 0x20000) != 0} {
            set may_be_halted 1
            error "Processor halted during post-reset readback"
        }
    } reason]

    if {$may_be_halted} {
        if {[catch {
            mower.cpu arp_poll
            if {[mower.cpu curstate] ne "running"} { resume }
        } cleanup_reason]} {
            echo "RESUME_CLEANUP_FAILED: $cleanup_reason"
            set failed 1
        }
    }
    if {[catch {adapter speed 100} cleanup_reason]} {
        echo "ADAPTER_CLEANUP_FAILED: $cleanup_reason"
        set failed 1
    }
    foreach {address original} [list 0xE000EDFC $original_demcr 0xE0042008 $original_freeze 0xE0042004 $original_cr] {
        if {[catch {
            mower.cpu write_memory $address 32 [list $original]
            if {[mower_reset_word $address 32] != $original} {
                error "Debug-register restore mismatch"
            }
        } cleanup_reason]} {
            echo "REGISTER_CLEANUP_FAILED: $cleanup_reason"
            set failed 1
        }
    }
    if {$failed} { error "Reset test failed: $reason; review cleanup log before proceeding" }
    echo "RESET_DEBUG_SETTINGS_RESTORED"
    echo "RESET_RECOVERY_COMPLETE_NO_FLASH_PROGRAM_COMMAND"
}
