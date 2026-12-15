import { test } from "node:test";
import assert from "node:assert/strict";
import { numberOf, pastedRange } from "../../birds/web/static/native-values.js";

test("Chart values preserve decimal precision, negatives and zero",()=>{
  assert.equal(numberOf("45517,5",true),45517.5);
  assert.equal(numberOf(" −0.07 ",true),-0.07);
  assert.equal(numberOf("0",false,0,0),0);
  assert.equal(numberOf("+42.02",false),42.02);
  assert.equal(numberOf("0.00123456789012345",false),0.00123456789012345);
});
test("Chart values never turn ambiguous cells into zeros or discard precision",()=>{
  for (const raw of ["", " ", "2 500", "NaN", "1e2", "42%", "=1+1", "Infinity",
                     "1000000000001", "1,23.4", "1.123456789012345", "0."+"0".repeat(335)+"1"])
    assert.equal(numberOf(raw,true),null);
  assert.equal(numberOf("1,234",false),null);
  assert.equal(numberOf("-1",false,0),null);
  assert.equal(numberOf("1",true,undefined,0),null);
});

test("Paste a rectangular spreadsheet range atomically, retaining order and precision",()=>{
  assert.deepEqual(pastedRange("1\t2,5\r\n3\t4\r\n",2,2,true),[["1","2,5"],["3","4"]]);
  for (const raw of ["1\t2\n3", "7\t8\t9", "1\n2\n3", "1\t", "1\n=SUM(A1)", "4\n-5", "1\n\n"])
    assert.equal(pastedRange(raw,2,2,false,0),null);
});
