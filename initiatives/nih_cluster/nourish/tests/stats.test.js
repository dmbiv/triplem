import assert from 'node:assert/strict';
import { test } from 'node:test';

import { bhAdjust, betainc, invert, mean, median, mulberry32, ols, randn, tCritical, tTwoSidedP, variance } from '../app/js/stats.js';

const close = (a, b, tol = 1e-3) => assert.ok(Math.abs(a - b) <= tol, `${a} != ${b} (tol ${tol})`);

test('t distribution matches textbook values', () => {
  close(tTwoSidedP(2.228, 10), 0.05, 5e-4);
  close(tTwoSidedP(2.0, 10), 0.0734, 5e-4);
  close(tTwoSidedP(1.96, 1e6), 0.05, 5e-4);
  close(tTwoSidedP(12.706, 1), 0.05, 5e-4);
  assert.equal(tTwoSidedP(0, 7), 1);
  close(tCritical(10), 2.228, 2e-3);
  close(tCritical(1), 12.706, 2e-2);
  close(tCritical(30), 2.042, 2e-3);
});

test('incomplete beta symmetric case', () => {
  close(betainc(0.5, 2, 2), 0.5, 1e-10);
  close(betainc(0.3, 1, 1), 0.3, 1e-10);
});

test('basic summaries', () => {
  assert.equal(mean([1, 2, 3, 4]), 2.5);
  assert.equal(median([5, 1, 3]), 3);
  assert.equal(median([4, 1, 3, 2]), 2.5);
  close(variance([2, 4, 4, 4, 5, 5, 7, 9]), 4.571428, 1e-5);
});

test('seeded RNG is reproducible and roughly uniform / normal', () => {
  const a = mulberry32(42);
  const b = mulberry32(42);
  for (let i = 0; i < 5; i++) assert.equal(a(), b());
  const r = mulberry32(7);
  const xs = Array.from({ length: 20000 }, () => randn(r));
  close(mean(xs), 0, 0.03);
  close(variance(xs), 1, 0.05);
});

test('matrix inverse', () => {
  const inv = invert([
    [4, 7],
    [2, 6],
  ]);
  close(inv[0][0], 0.6, 1e-12);
  close(inv[0][1], -0.7, 1e-12);
  close(inv[1][0], -0.2, 1e-12);
  close(inv[1][1], 0.4, 1e-12);
  assert.equal(invert([[1, 2], [2, 4]]), null);
});

test('OLS recovers known coefficients and standard errors', () => {
  // y = 1 + 2x exactly plus symmetric residuals: slope 2, intercept 1
  const X = [[1, 0], [1, 1], [1, 2], [1, 3], [1, 4]];
  const y = [1.1, 2.9, 5.1, 6.9, 9.0];
  const fit = ols(X, y);
  close(fit.beta[1], 1.98, 1e-9);
  close(fit.beta[0], 1.04, 1e-9);
  assert.equal(fit.df, 3);
  // residual SS by hand: residuals .06,-.12,.1,-.08,.04 -> .0036+.0144+.01+.0064+.0016 = .036
  close(fit.rss, 0.036, 1e-9);
  close(fit.se[1], Math.sqrt(0.036 / 3 / 10), 1e-9);
  assert.equal(ols([[1, 1], [1, 1], [1, 1]], [1, 2, 3]), null);
});

test('Benjamini-Hochberg', () => {
  const q = bhAdjust([0.01, 0.04, 0.03, 0.2]);
  close(q[0], 0.04, 1e-12);
  close(q[2], 0.05333, 1e-4);
  close(q[1], 0.05333, 1e-4);
  close(q[3], 0.2, 1e-12);
});
