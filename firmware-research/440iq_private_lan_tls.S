// Runs at the normal return of Backend's TLS-policy getter.
// The original getter has already produced its policy byte in [r4].
// Its saved registers remain on the stack. r5 is the backend number.
// Only backend 1 with a canonical RFC1918 IPv4 host can override TLS.
// All vendor hostnames, other backends and failed lookups retain policy.
    cmp r5, #1
    bne finish
    ldrb r0, [r4]
    cmp r0, #0
    beq finish
    sub sp, #104
    movs r0, #1
    movs r1, #100
    mov r2, sp
    add r3, sp, #100
    bl 0x0806f2f6
    cmp r0, #0
    beq release
    mov r0, sp
    movs r1, #0
    movs r2, #0
    movs r3, #0
    movs r6, #0
    movs r7, #0
    mov.w r12, #0
character:
    ldrb r5, [r0], #1
    add.w r12, r12, #1
    cmp.w r12, #100
    bhs release
    cmp r5, #0
    beq end_host
    cmp r5, #46
    beq dot
    subs r5, #48
    cmp r5, #9
    bhi release
    cmp r3, #3
    bhs release
    cmp r3, #0
    beq digit
    cmp r2, #0
    beq release
digit:
    adds r3, #1
    add.w r2, r2, r2, lsl #2
    add.w r2, r5, r2, lsl #1
    cmp r2, #255
    bhi release
    b character
dot:
    cmp r3, #0
    beq release
    cmp r1, #3
    bhs release
    cmp r1, #0
    bne second_octet
    mov r6, r2
second_octet:
    cmp r1, #1
    bne next_octet
    mov r7, r2
next_octet:
    adds r1, #1
    movs r2, #0
    movs r3, #0
    b character
end_host:
    cmp r1, #3
    bne release
    cmp r3, #0
    beq release
    cmp r6, #10
    beq allow_lan
    cmp r6, #192
    bne check_172
    cmp r7, #168
    beq allow_lan
    b release
check_172:
    cmp r6, #172
    bne release
    cmp r7, #16
    blo release
    cmp r7, #31
    bhi release
allow_lan:
    movs r0, #0
    strb r0, [r4]
release:
    add sp, #104
finish:
    movs r0, #1
    pop {r1, r4, r5, r6, r7, pc}
