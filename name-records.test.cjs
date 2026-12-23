'use strict'

const test = require('node:test')
const assert = require('node:assert/strict')
const { displayRecords } = require('./name-records.cjs')

test('keep three astronomy club targets without inferring their owners', () => {
  const rows = [
    { name: 'dome.club.example', type: 'A', ttl: 0, value: '192.0.2.7' },
    { name: 'photos.club.example', type: 'AAAA', ttl: 60, value: '2001:db8::7' },
    { name: 'shop.club.example', type: 'CNAME', ttl: 120, value: 'shop.vendor.example' }
  ]
  assert.deepEqual(displayRecords(rows), rows)
})

test('show text and unfamiliar records by name, kind and lifetime only', () => {
  const name = 'dome.club.example'
  for (const type of ['TXT', ' tXt ', 'OTHER']) {
    const row = Object.freeze({ name, type, ttl: 300, value: 'club-proof',
      raw: { text: 'club-proof' }, comment: 'club-proof' })
    assert.deepEqual(displayRecords([row]), [{ name, type: type.trim().toUpperCase(), ttl: 300 }])
  }
})

test('reject incomplete batches without including provider data in errors', () => {
  const record = { name: 'shop.club.example', type: 'A', ttl: 60, value: '192.0.2.9' }
  for (const invalid of [null, { ...record, ttl: 'club-proof' }, { ...record, value: null }]) {
    assert.throws(() => displayRecords([record, invalid]), error =>
      error instanceof TypeError && !error.message.includes('club-proof'))
  }
})
