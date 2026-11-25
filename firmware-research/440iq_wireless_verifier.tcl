# Reuse pinned identity, reset, binary comparison and failure-hold helpers.
# This process overrides only scope/phase/startup; never sources an adapter.
source [find 440iq_owner_auth.tcl]

proc fw_outside_unchanged {observed original} {
    if {[file size $observed]!=0x200000 || [file size $original]!=0x200000} {error "Exact2MiB images required"}
    foreach {offset bytes} {0 0x1A0000 0x1C0000 0x20000} {
        if {[fw_read $observed $offset $bytes] ne [fw_read $original $offset $bytes]} {
            error "Flash differs outside verifier sectors21/23; no restoration permitted"
        }
    }
}

proc fw_boot_and_read {artifacts run phase expected} {
    global fw_may_halt
    # The complete before-boot image has already matched. Let configuration
    # finish without a long debug read during its native power cycle.
    fw_reset_boot halt
    resume
    set fw_may_halt 0
    set started 0
    for {set i 0} {$i<60} {incr i} {
        mower.cpu arp_poll
        if {([fw_word 0xE000EDF0]&0x20000)!=0} {set fw_may_halt 1;error "Application halted at startup"}
        if {[fw_word 0xE000ED08]==0x08020000} {set started 1;break}
        sleep 500
    }
    if {!$started} {error "Initial app startup not observed; keep power/probe connected"}
    echo "$phase INITIAL_APP_SEEN_POSTBOOT_IMAGE_PROOF_PENDING"
}

proc fw_phase {artifacts run phase} {
    global fw_dirty fw_write_count fw_original_cr fw_original_freeze fw_original_demcr
    if {$phase ni {candidate original}} {error "Unexpected verifier phase"}
    set expected [file join $artifacts "$phase-full.bin"]
    set original [file join $artifacts original-full.bin]
    # Explicit recovery may start from our held debug state. Always return to
    # the known normal state, never retain failure-hold values as the baseline.
    set fw_original_cr 0;set fw_original_freeze 0x1000;set fw_original_demcr 0x01000000
    fw_reset_boot init
    if {([fw_word 0x40023C00]&0x600)!=0} {error "Flash caches still enabled; no erase"}
    adapter speed 500
    set before [file join $run "$phase-before.bin"]
    fw_new_dump $before 0x08000000 0x200000
    if {$phase eq "candidate"} {
        if {![fw_same $before $original 0x200000]} {error "Install requires exact accepted e596 image"}
    } else {fw_outside_unchanged $before $original}
    foreach {sector offset} {21 0x1A0000 23 0x1E0000} {
        set sector_file [file join $artifacts [format "%s-sector-%02d.bin" $phase $sector]]
        if {[file size $sector_file]!=0x20000} {error "Wrong verifier sector length"}
        if {[fw_read $before $offset 0x20000] eq [fw_read $sector_file 0 0x20000]} {continue}
        fw_halted
        set fw_dirty 1;incr fw_write_count
        if {$fw_write_count>2} {error "Two-sector write budget exceeded"}
        echo "$phase ERASE_AND_WRITE_SECTOR $sector"
        echo [flash erase_sector 0 $sector $sector]
        echo [flash write_bank 0 $sector_file $offset]
        fw_halted
        set captured [file join $run [format "%s-sector-%02d-readback.bin" $phase $sector]]
        fw_new_dump $captured [expr {0x08000000+$offset}] 0x20000
        if {![fw_same $captured $sector_file 0x20000]} {error "Verifier sector readback differs"}
    }
    set after [file join $run "$phase-before-boot.bin"]
    fw_new_dump $after 0x08000000 0x200000
    if {![fw_same $after $expected 0x200000]} {error "Complete image differs; do not boot"}
    echo "$phase FULL_IMAGE_EXACT_BEFORE_BOOT"
    fw_boot_and_read $artifacts $run $phase $expected
    if {$phase eq "original"} {set fw_dirty 0}
    echo "$phase PHASE_COMPLETE"
}

proc mower_wireless_verifier {artifacts run mode} {
    if {$mode ni {install restore}} {error "One install or explicit restoration only"}
    set cr [fw_word 0xE0042004];set freeze [fw_word 0xE0042008];set demcr [fw_word 0xE000EDFC]
    set normal [expr {$cr==0 && $freeze==0x1000 && $demcr==0x01000000}]
    set held [expr {$cr==7 && $freeze==0x1800 && ($demcr==0x01000000 || $demcr==0x01000001)}]
    if {!$normal && !($mode eq "restore" && $held)} {
        error "Only normal debug state or explicit known failure-hold restoration is permitted"
    }
    mower_owner_auth $artifacts $run $mode
    echo "WIRELESS_VERIFIER_NATIVE_COMPLETE_POSTBOOT_PROOF_PENDING"
}
