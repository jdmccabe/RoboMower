# Offline only; reuse proven target mocks, then specialize current-baseline
# recovery. No real adapter/target configuration is loaded.
set channel [open [find test_440iq_first_write.tcl] r];set code [read $channel];close $channel
set split [string first "set fw_artifacts " $code]
if {$split<0} {error "Recovery mock definitions not found"}
eval [string range $code 0 [expr {$split-1}]]
source [find verified_worker_recovery.tcl]
rename mower.cpu original_mock_cpu
proc mower.cpu {args} {
    global mode registers state flags workarea s6 s23
    set op [lindex $args 0];set address [lindex $args 1]
    if {$op eq "configure"} {
        check {$args in {{configure -work-area-phys 0x20010000 -work-area-size 0x8000 -work-area-backup 1} {configure -work-area-phys 0x20000000 -work-area-size 0x8000 -work-area-backup 1}}} "Unexpected recovery work area"
        set workarea [lindex $args 2];return
    }
    if {$op eq "write_memory" && $address eq "0x20000000"} {
        set value [lindex [lindex $args 3] 0]
        check {[lindex $args 2]==16 && $value in {42405 46774}} "Unsafe recovery boot flag"
        if {$value==46774} {check {$s6 eq "original" && $s23 eq "original"} "Normal-app flag before complete restore"}
        lappend flags $value;dict set registers $address $value;return
    }
    if {$op eq "read_memory" && $address eq "0x40023C0C" && $mode eq "busy_stuck"} {return 0x00010000}
    set result [original_mock_cpu {*}$args]
    if {$op eq "read_memory"} {return [list [format "0x%08X" [lindex $result 0]]]}
    return $result
}
rename flash original_mock_flash
proc flash {op args} {
    global mode state registers workarea s6 s23 erases writes
    if {$op eq "erase_sector"} {
        check {$workarea==0x20010000 && [dict get $registers 0x20000000]==42405} "Recovery algorithm can overwrite boot flag"
        return [original_mock_flash $op {*}$args]
    }
    if {$op eq "write_bank"} {
        check {$state eq "halted" && [llength $args]==3 && [lindex $args 0]==0} "Unsafe recovery program call"
        set path [lindex $args 1];set offset [lindex $args 2]
        check {[file size $path]==0x20000 && [regexp {^baseline-sector-(06|23)\.bin$} [file tail $path] match number]} "Wrong recovery sector file"
        set sector [expr {$number eq "06" ? 6 : 23}]
        check {($sector==6 && $offset==0x40000) || ($sector==23 && $offset==0x1E0000)} "Wrong recovery offset"
        lappend writes $sector
        if {$mode eq "write_error"} {error "Injected recovery write failure"}
        if {$sector==6} {set s6 original} else {set s23 original}
        return
    }
    return [original_mock_flash $op {*}$args]
}
proc cortex_m {name value} {check {$name eq "vector_catch" && $value eq "none"} "Unexpected recovery vector setting"}
proc sleep {ms} {check {$ms in {100 500}} "Unbounded recovery delay"}
proc dump_image {path address bytes} {
    if {[string match *restored-after-boot.bin $path]} {error "Immediate postboot dump is forbidden; separate stable proof required"}
    global recovery_test_root recovery_artifacts mode s6 s23
    if {$bytes==0x200000} {
        check {$address==0x08000000} "Wrong recovery full-read base"
        set source [file join $recovery_test_root fixtures "$s6-$s23.bin"]
        if {$mode eq "outside_bad" || ($mode eq "full_mismatch" && [file tail $path] eq "restored-before-boot.bin") || ($mode eq "postboot_mismatch" && [file tail $path] eq "restored-after-boot.bin")} {set source [file join $recovery_test_root fixtures outside-bad.bin]}
    } else {
        check {$bytes==0x20000 && $address in {134479872 136183808}} "Wrong recovery sector read"
        set number 06;if {$address==0x081E0000} {set number 23}
        set source [file join $recovery_artifacts baseline-sector-$number.bin]
        if {$mode eq "corrupt_sector_verify"} {set source [file join $recovery_test_root fixtures bad-sector.bin]}
    }
    file copy $source $path
}
set count 0
foreach name {candidate partial footer_torn already_exact failed_observer_debug bad_debug busy_stuck outside_bad erase_error write_error corrupt_sector_verify full_mismatch app_timeout boot_halts cleanup_error} {
    setup_mock $name
    dict set registers 0xE0042004 0;dict set registers 0xE0042008 0x1000
    dict set registers 0x40023C0C 0;dict set registers 0x20000000 0xF000
    set s6 candidate;set s23 candidate;set workarea 0x20000000;set flags {}
    if {$name eq "partial"} {set s6 erased;set s23 original}
    if {$name eq "footer_torn"} {set s6 candidate;set s23 erased}
    if {$name eq "already_exact"} {set s6 original;set s23 original}
    if {$name eq "failed_observer_debug"} {dict set registers 0xE0042004 7;dict set registers 0xE0042008 0x1800;dict set registers 0xE000EDFC 0x01000001}
    if {$name eq "bad_debug"} {dict set registers 0xE000EDFC 0x01000002}
    set run [file join $recovery_test_root $name];file mkdir $run
    set failed [catch {mower_ram_worker_restore $recovery_artifacts $run} reason]
    if {$name in {candidate partial footer_torn already_exact failed_observer_debug}} {
        check {!$failed && $state eq "running" && $s6 eq "original" && $s23 eq "original"} "Recovery failed: $name $reason"
        check {$flags eq "42405 46774" && $workarea==0x20000000} "Recovery flag/work-area sequence differs"
        check {[dict get $registers 0xE0042004]==0 && [dict get $registers 0xE0042008]==0x1000 && [dict get $registers 0xE000EDFC]==0x01000000} "Recovery left temporary reset/freeze settings"
        if {$name eq "already_exact"} {check {$erases eq "" && $writes eq ""} "Unchanged baseline rewritten"}
        if {$name eq "partial"} {check {$erases eq "6" && $writes eq "6"} "Unchanged footer rewritten"}
    } else {
        check {$failed} "Recovery failure silently accepted: $name"
        if {$name in {bad_debug busy_stuck outside_bad}} {check {$erases eq "" && $writes eq ""} "Recovery preflight failure modified flash"}
        if {$name in {erase_error write_error corrupt_sector_verify full_mismatch}} {check {$state eq "halted" && $flags eq "42405" && $resumes==0} "Dirty recovery resumed or selected app"}
    }
    incr count;echo "OFFLINE_RAM_RECOVERY_PASS $name"
}
echo "OFFLINE_RAM_RECOVERY_TESTS_PASSED_$count"
shutdown
