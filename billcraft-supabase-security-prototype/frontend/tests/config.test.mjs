import test from 'node:test';
import assert from 'node:assert/strict';
import {
  isExpectedProjectUrl,
  isSafeSupabaseApiKey,
  validateFrontendConfiguration,
} from '../src/supabaseConfig.js';

function legacyKey(role) {
  const encode = (value) => Buffer.from(JSON.stringify(value)).toString('base64url');
  return `${encode({ alg: 'HS256', typ: 'JWT' })}.${encode({ iss: 'supabase', role, exp: 4000000000 })}.synthetic-signature`;
}

test('accepts the publishable key family only', () => {
  assert.equal(isSafeSupabaseApiKey('sb_publishable_test-key_123'), true);
  assert.equal(isSafeSupabaseApiKey('sb_secret_test-key_123'), false);
  assert.equal(isSafeSupabaseApiKey('sb_service_role_test-key'), false);
});

test('legacy key support is limited to an anon-role JWT shape', () => {
  assert.equal(isSafeSupabaseApiKey(legacyKey('anon')), true);
  assert.equal(isSafeSupabaseApiKey(legacyKey('service_role')), false);
  assert.equal(isSafeSupabaseApiKey('eyJ.invalid.signature'), false);
});

test('project URL must match the explicit HTTPS host', () => {
  assert.equal(isExpectedProjectUrl('https://prototype.supabase.co', 'prototype.supabase.co'), true);
  assert.equal(isExpectedProjectUrl('https://attacker.example', 'prototype.supabase.co'), false);
  assert.equal(isExpectedProjectUrl('https://prototype.supabase.co/other', 'prototype.supabase.co'), false);
});

test('build configuration rejects disallowed keys without including values in errors', () => {
  const env = {
    VITE_SUPABASE_URL: 'https://prototype.supabase.co',
    VITE_SUPABASE_PROJECT_HOST: 'prototype.supabase.co',
    VITE_SUPABASE_PUBLISHABLE_KEY: 'sb_secret_synthetic-value',
  };
  assert.throws(() => validateFrontendConfiguration(env), (error) => {
    assert.equal(error.message, 'Invalid Supabase frontend configuration.');
    assert.equal(error.message.includes('synthetic-value'), false);
    return true;
  });
});

test('build configuration rejects a separate service-role variable without exposing it', () => {
  assert.throws(() => validateFrontendConfiguration({
    VITE_SUPABASE_SERVICE_ROLE_KEY: 'synthetic-service-role-value',
  }), (error) => {
    assert.equal(error.message, 'Invalid Supabase frontend configuration.');
    assert.equal(error.message.includes('synthetic-service-role-value'), false);
    return true;
  });
});
