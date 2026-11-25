# Run only after owner confirms battery power, stopped mower and motor isolation.
# Generic MEM-AP reads; no core-control or target-memory write commands.
proc mower_assert_word {label address width expected} {
    set value [lindex [mower.mem read_memory $address $width 1] 0]
    echo [format "READ %s 0x%08X" $label $value]
    if {$value != $expected} {
        error [format "Unexpected %s: expected 0x%08X" $label $expected]
    }
    return $value
}

proc mower_verify_identity {} {
    mower_assert_word DBGMCU_IDCODE 0xE0042000 32 0x10006434
    mower_assert_word CPUID 0xE000ED00 32 0x410FC241
    mower_assert_word FLASH_SIZE_KIB 0x1FFF7A22 16 2048
    mower_assert_word FLASH_OPTCR 0x40023C14 32 0x0FFFAAED
    mower_assert_word FLASH_OPTCR1 0x40023C18 32 0x0FFF0000
    mower_assert_word INITIAL_SP 0x08000000 32 0x10000810
    mower_assert_word RESET_VECTOR 0x08000004 32 0x0801F165
    echo "IDENTITY_AND_RDP0_VERIFIED"
}
