# Reuse the existing mock target only, before its old test cases execute.
set fixture_source [open [find test_owner_auth_controller.tcl] r]
set fixture_text [read $fixture_source];close $fixture_source
set marker [string first "\nset owner_artifacts " $fixture_text]
if {$marker<0} {error "Pinned mock target boundary missing"}
eval [string range $fixture_text 0 [expr {$marker-1}]]
source [find 440iq_wireless_verifier.tcl]

rename flash verifier_mock_flash
proc flash {command args} {
    global mode erases writes sector_states
    if {$mode eq "erase_second" && $command eq "erase_sector" && [lindex $args 1]==23} {
        lappend erases 23;dict set sector_states 23 erased;error "Injected second erase failure"
    }
    if {$mode eq "write_second" && $command eq "write_bank" && [lindex $args 2]==0x1E0000} {
        lappend writes [file tail [lindex $args 1]];error "Injected second write failure"
    }
    return [uplevel 1 [linsert $args 0 verifier_mock_flash $command]]
}
rename dump_image verifier_mock_dump
proc dump_image {path address bytes} {
    if {[string match *after-boot.bin $path]} {error "Do not hold debug access across native configuration cycle"}
    verifier_mock_dump $path $address $bytes
}

set owner_artifacts [file join $owner_test_root artifacts]
set cases {install_success restore_original restore_partial restore_footer_erased restore_held restore_held_native_hex bad_identity bad_bank_size bad_debug baseline_mismatch short_read wrong_reset_pc reset_error cache_enabled erase_error erase_second write_error write_second corrupt_sector_verify corrupt_full_verify app_timeout boot_halts install_cleanup_error restore_outside_bad}
set count 0
foreach case_name $cases {
    setup_mock $case_name
    dict set registers 0xE0042004 0;dict set registers 0xE0042008 0x1000
    dict set sector_states 5 original;dict set sector_states 6 original
    if {$case_name eq "restore_partial"} {dict set sector_states 21 erased}
    if {$case_name in {restore_held restore_held_native_hex}} {
        dict set registers 0xE0042004 7;dict set registers 0xE0042008 0x1800;dict set registers 0xE000EDFC 0x01000001
        dict set sector_states 21 candidate;dict set sector_states 23 erased
        set state halted;dict set registers 0xE000EDF0 0x20000
        if {$case_name eq "restore_held_native_hex"} {dict set registers 0xE000EDFC 0x1000001}
    }
    if {$case_name eq "bad_debug"} {dict set registers 0xE0042004 1}
    set run [file join $owner_run_root $case_name];file mkdir $run
    set operation install
    if {[string match restore_* $case_name]} {set operation restore}
    set failed [catch {mower_wireless_verifier $owner_artifacts $run $operation} reason]
    foreach n $erases {check {$n in {21 23}} "Erase escaped verifier scope"}
    check {[llength $erases]<=2 && [llength $writes]<=2} "Operation retried a write"
    check {[dict get $sector_states 5] eq "original" && [dict get $sector_states 6] eq "original"} "Unrelated bootstrap sectors changed"
    if {$case_name in {install_success restore_original restore_partial restore_footer_erased restore_held restore_held_native_hex}} {
        check {!$failed && $state eq "running" && !$fw_dirty} "Successful verifier case failed: $case_name $reason"
        set expected original;if {$operation eq "install"} {set expected candidate}
        foreach n {21 23} {check {[dict get $sector_states $n] eq $expected} "Wrong final verifier sector state"}
        check {$resets eq "init halt" && $resumes==1} "Unexpected reset/boot retry"
        check {[dict get $registers 0xE0042004]==0 && [dict get $registers 0xE0042008]==0x1000 && [dict get $registers 0xE000EDFC]==0x01000000} "Normal debug restoration failed"
        if {$case_name eq "install_success"} {check {$erases eq "21 23"} "Footer was not written last"}
        if {$case_name eq "restore_original"} {check {[llength $writes]==0} "Exact baseline was unnecessarily rewritten"}
        if {$case_name eq "restore_partial"} {check {$erases eq "21"} "Partial restore touched exact footer"}
    } else {
        check {$failed} "Injected failure accepted: $case_name"
        if {$case_name in {bad_identity bad_bank_size bad_debug baseline_mismatch short_read wrong_reset_pc reset_error cache_enabled restore_outside_bad}} {
            check {[llength $erases]==0 && [llength $writes]==0} "Preflight failure caused a flash write"
        }
        if {$case_name in {erase_error erase_second write_error write_second corrupt_sector_verify corrupt_full_verify app_timeout boot_halts}} {
            check {$state eq "halted" && $fw_dirty} "Unsafe resume after incomplete operation: $case_name"
        }
        if {$case_name eq "install_cleanup_error"} {check {$state eq "running" && [llength $writes]==2} "Cleanup failure caused another write"}
    }
    incr count;echo "OFFLINE_WIRELESS_VERIFIER_CONTROLLER_PASS $case_name"
}
echo "OFFLINE_WIRELESS_VERIFIER_CONTROLLER_TESTS_PASSED_$count"
shutdown
