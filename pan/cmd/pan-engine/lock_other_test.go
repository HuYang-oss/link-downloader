//go:build !windows

package main

import "testing"

func TestLockDirExclusive(t *testing.T) {
	dir := t.TempDir()
	unlock1, err := lockDir(dir)
	if err != nil {
		t.Fatalf("first lockDir failed: %v", err)
	}
	if unlock2, err := lockDir(dir); err == nil {
		unlock2()
		unlock1()
		t.Fatal("expected second lockDir on same directory to fail while locked")
	}
	unlock1()

	unlock3, err := lockDir(dir)
	if err != nil {
		t.Fatalf("lockDir after unlock failed: %v", err)
	}
	unlock3()
}
