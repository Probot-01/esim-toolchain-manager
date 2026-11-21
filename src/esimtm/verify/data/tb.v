// esimtm verify: compile with iverilog, run with vvp; prints ESIMTM_IVERILOG_OK
module tb;
  reg [3:0] q;
  integer i;
  initial begin
    q = 0;
    for (i = 0; i < 5; i = i + 1) q = q + 1;
    if (q == 5) $display("ESIMTM_IVERILOG_OK %0d", q);
    else $display("ESIMTM_IVERILOG_BAD %0d", q);
    $finish;
  end
endmodule
