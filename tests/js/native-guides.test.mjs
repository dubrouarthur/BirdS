import test from "node:test";
import assert from "node:assert/strict";
import { snapAxis } from "../../birds/web/static/native-guides.js";

function check(value, pixels, targets, position, line) {
  const result=snapAxis(value,.2,pixels,targets);
  assert.ok(Math.abs(position-result.position)<1e-9);
  if (line===undefined) assert.equal(result.line,undefined);
  else assert.ok(Math.abs(line-result.line)<1e-9);
}

test("slide centre and edges have a three CSS pixel radius at any scale",()=>{
  check(.403,1000,[],.4,.5);
  check(.4031,1000,[],.4031);
  check(.002,1000,[],0,0);
  check(.798,1000,[],.8,1);
  check(.409,300,[],.4,.5);
  check(.409,600,[],.409);
});

test("neighbours align at corresponding edges, centres and adjacent edges",()=>{
  const peers=[[.27,.18]];
  check(.269,1000,peers,.27,.27);
  check(.251,1000,peers,.25,.45);
  check(.259,1000,peers,.26,.36);
  check(.071,1000,peers,.07,.27);
  check(.448,1000,peers,.45,.45);
});

test("closest valid target wins, avoiding out-of-slide positions and rounding-only edits",()=>{
  check(.402,1000,[[.403,.18]],.403,.403);
  check(.001,400,[[.199,.15]],0,0);
  check(.799,400,[[.801,.16]],.8,1);
  assert.equal(snapAxis(.1,.2,500,[[.3,.3]]).position,.1);
});
