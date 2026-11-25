# Offline controller guards. Real flash behavior is modeled separately by
# test_ram_flash_worker.py. No adapter or physical target is configured here.
set f [open [find test_inert_handoff.tcl] r];set text [read $f];close $f
set split [string first "\nset count 0\n" $text];if {$split<0} {error "Observer mock definitions missing"}
eval [string range $text 0 [expr {$split-1}]]
source [find ram_flash_observer.tcl]
rename mower.cpu inert_mock_cpu
proc mower.cpu {args} {
    global hphase hmode hregs
    if {[lindex $args 0] eq "read_memory" && [lindex $args 1]==0x20000800} {
        if {$hmode eq "worker_error"} {return {0x80000008 16 6 0}}
        return {10 0 23 131070}
    }
    return [inert_mock_cpu {*}$args]
}
proc wait_halt {timeout} {
    global hphase hmode hstate hpc hreason hregs
    if {$timeout==45000 || $timeout==120000} {
        set hstate halted;set hreason breakpoint;dict set hregs 0xE000EDF0 0x20000
        if {$hphase eq "initial"} {
            set hphase body;set hpc 0x0801CF76;dict set hregs 0x20000000 0
        } elseif {$hphase eq "worker"} {
            set hphase reset;set hpc 0x0801F164;dict set hregs 0x20000000 46774
            dict set hregs 0x40023874 0x14000000;dict set hregs 0x40023C0C 0;dict set hregs 0x40023C10 0x80000000
            if {$hmode eq "worker_error"} {dict set hregs 0x20000000 0xF000}
            if {$hmode eq "wrong_reset_flag"} {dict set hregs 0x20000000 0xF000}
            if {$hmode eq "reset_before_done"} {set hpc 0x20000700;set hreason debug-request;dict set hregs 0x20000000 0xF000}
        } else {error "Unexpected long observer wait"}
    } else {hcheck {$timeout==5000} "Unbounded flash observer wait"}
    hcheck {$hstate eq "halted"} "Observer halt missing"
}
proc resume {} {
    global hphase hmode hstate hpc hreason hregs
    set hreason breakpoint
    switch -- $hphase {
        body {set hphase handoff;set hpc 0x0801CFA8;dict set hregs 0x20000000 0xF000}
        handoff {set hphase worker;set hstate running;set hpc 0x20000008;dict set hregs 0xE000EDF0 0}
        reset {
            set hphase app;set hstate running;dict set hregs 0xE000EDF0 0
            dict set hregs 0xE000ED08 [expr {$hmode eq "app_timeout" ? 0 : 0x08020000}]
        }
        default {error "Unexpected flash observer resume"}
    }
}
proc dump_image {path address bytes} {
    global flash_observer_root hmode
    set name expected-after.bin
    if {$address==0x08000000 && $bytes==0x200000} {
        if {[file tail $path] eq "flash-before.bin"} {set name expected-before.bin}
        if {$hmode eq "preimage_mismatch" && [file tail $path] eq "flash-before.bin"} {set name expected-after.bin}
        if {$hmode eq "before_boot_mismatch" && [file tail $path] eq "flash-before-boot.bin"} {set name expected-before.bin}
        if {$hmode eq "after_boot_mismatch" && [file tail $path] eq "flash-after-boot.bin"} {set name expected-before.bin}
    } elseif {$address==0x100007B8 && $bytes==24} {
        set name expected-header.bin;if {$hmode eq "header_mismatch"} {set name wrong-header.bin}
    } elseif {$address==0x20000000 && $bytes==266240} {
        set name expected-worker.bin;if {$hmode eq "ram_mismatch"} {set name wrong-worker.bin}
    } else {error "Unexpected flash observer dump"}
    file copy [file join $flash_observer_root $name] $path
}
set count 0
foreach case_name {normal bad_debug preimage_mismatch header_mismatch body_failed bad_entry ram_mismatch missing_permit reset_before_done worker_error wrong_reset_flag before_boot_mismatch app_timeout after_boot_mismatch cleanup_failure} {
    setup_header_mock $case_name
    dict set hregs 0xE0042004 0
    if {$case_name eq "bad_debug"} {dict set hregs 0xE0042004 0x20}
    dict set hregs 0x0801CF76 4;dict set hregs 0x0801CFA8 0x47C0;dict set hregs 0x20000104 0
    set run [file join $flash_observer_root $case_name];file mkdir $run
    foreach name {expected-before.bin expected-after.bin expected-worker.bin expected-header.bin} {file copy [file join $flash_observer_root $name] [file join $run $name]}
    if {$case_name ne "missing_permit"} {set p [open [file join $run permit-worker-execution] w];puts $p "TEST_ONLY_PERMISSION";close $p}
    set failed [catch {mower_ram_flash_observer $run} reason]
    hcheck {$hflags eq "" && $hresets eq ""} "Observer changed boot flag or issued reset"
    if {$case_name eq "normal"} {
        hcheck {!$failed && $hstate eq "running" && [dict size $hbps]==0} "Normal flash observer failed: $reason"
        hcheck {[dict get $hregs 0xE0042004]==0 && [dict get $hregs 0xE0042008]==0x1000 && [dict get $hregs 0xE000EDFC]==0x01000000} "Observer debug cleanup differs"
    } else {
        hcheck {$failed} "Flash observer failure silently accepted: $case_name"
        if {$case_name ne "bad_debug"} {hcheck {$hstate eq "halted"} "Failed observer did not hold: $case_name"}
        if {$case_name in {bad_debug preimage_mismatch}} {hcheck {![file exists [file join $run observer-ready]]} "Staging allowed before preflight"}
    }
    incr count;echo "OFFLINE_RAM_FLASH_OBSERVER_PASS $case_name"
}
echo "OFFLINE_RAM_FLASH_OBSERVER_TESTS_PASSED_$count"
shutdown
