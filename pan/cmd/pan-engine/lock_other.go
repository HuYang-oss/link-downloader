//go:build !windows

package main

import (
	"os"
	"path/filepath"
	"syscall"
)

// lockDir 独占锁定数据目录里的锁文件：同一份任务列表同一时间只能有一个引擎使用。
func lockDir(dir string) (func(), error) {
	f, err := os.OpenFile(filepath.Join(dir, "engine.lock"), os.O_CREATE|os.O_RDWR, 0o600)
	if err != nil {
		return nil, err
	}
	if err := syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		_ = f.Close()
		return nil, err
	}
	return func() {
		_ = syscall.Flock(int(f.Fd()), syscall.LOCK_UN)
		_ = f.Close()
	}, nil
}
