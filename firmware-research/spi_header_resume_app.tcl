# Deliberate recovery from the failed safe breakpoint check only.
# No reset, flash, SPI, staging or payload operation. Source defines, not runs.
source [find 440iq_owner_auth.tcl]
proc mower_header_resume_app {} {
    fw_halted
    set registers [mower.cpu get_reg -force {pc msp}]
    if {([dict get $registers pc] & 0xFFFFFFFE) != 0x0801F164 ||
        [dict get $registers msp] != 0x10000810 ||
        [lindex [mower.cpu read_memory 0x20000000 16 1] 0] != 46774} {
        error "Recovery precondition differs; keep halted for inspection"
    }
    foreach {address expected} {0x08000000 0x10000810 0x08000004 0x0801F165 0x08020000 0x10000F10 0x08020004 0x081AE649} {
        if {[fw_word $address] != $expected} { error "Recovery vector identity differs" }
    }
    catch {rbp 0x0801F164}
    catch {rbp 0x0801CE1C}
    cortex_m vector_catch none
    resume
    set started 0
    for {set i 0} {$i < 60} {incr i} {
        mower.cpu arp_poll
        if {([fw_word 0xE000EDF0] & 0x20000) != 0} { error "Recovery resume halted unexpectedly" }
        if {[fw_word 0xE000ED08] == 0x08020000} {set started 1;break}
        sleep 500
    }
    if {!$started} {error "Known application did not resume within30 seconds"}
    # Exact values restored by the accepted owner-auth installation; no target
    # debug access intervened before the failed header check except that check.
    foreach {address value} {0xE000EDFC 0x01000000 0xE0042008 0x00001000 0xE0042004 0x00000000} {
        mower.cpu write_memory $address 32 [list $value]
        if {[fw_word $address] != $value} {error "Recovery debug readback differs"}
    }
    echo "HEADER_RECOVERY_NORMAL_APP_RESUMED_DEBUG_RESTORED_NO_FLASH_WRITE"
}
