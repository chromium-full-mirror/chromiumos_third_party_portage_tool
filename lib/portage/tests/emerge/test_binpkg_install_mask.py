# Copyright 2026 The ChromiumOS Authors
# Distributed under the terms of the GNU General Public License v2

import io
import tarfile
import tempfile

from _emerge.BinpkgExtractorAsync import (
	BinpkgExtractorAsync,
	_install_mask_tar_excludes,
)
from portage import os
from portage.tests import TestCase
from portage.util._eventloop.global_event_loop import global_event_loop


class BinpkgInstallMaskTestCase(TestCase):

	def _extract(self, tmp_dir, members, install_mask):
		"""Pack members into a plain tar and extract via BinpkgExtractorAsync."""
		# BinpkgExtractorAsync handles plain tar via cat | tar (no bz2/xpak needed).
		tar_path = os.path.join(tmp_dir, "pkg.tar")
		with tarfile.open(tar_path, "w") as tf:
			for member in members:
				info = tarfile.TarInfo(member)
				info.size = 1
				tf.addfile(info, io.BytesIO(b"x"))

		image_dir = os.path.join(tmp_dir, "image")
		os.makedirs(image_dir)
		extractor = BinpkgExtractorAsync(
			background=True,
			env={"PATH": os.environ.get("PATH", "")},
			features=set(),
			image_dir=image_dir,
			install_mask=install_mask,
			pkg_path=tar_path,
			scheduler=global_event_loop(),
		)
		extractor.start()
		extractor.wait()
		self.assertEqual(extractor.returncode, os.EX_OK)
		return image_dir

	def testInstallMaskTarExcludesFiltering(self):
		"""Verify only safe anchored INSTALL_MASK patterns are translated."""
		# Keep anchored /... patterns; defer unanchored, trailing-/, relative,
		# and ?[]\ patterns to install_mask_dir().
		mask = " ".join((
			"/usr/lib/debug", "/build/rootfs/dlc*", "/usr/lib*/*.la",
			"*.a", "*/.keep*", "/var/empty/", "/", "/a/../b",
			"/usr/share/chromeos-assets/[^i]*", "/foo/bar?",
		))
		self.assertEqual(
			_install_mask_tar_excludes(mask),
			["./usr/lib/debug", "./build/rootfs/dlc*", "./usr/lib*/*.la"],
		)
		# Any -pattern negation disables tar exclusion since tar cannot unmask.
		self.assertEqual(
			_install_mask_tar_excludes("/usr/lib/debug -/usr/lib/debug/keep"), [],
		)

	def testExtractWithInstallMask(self):
		"""Verify anchored patterns skip extraction while negations fall back."""
		members = (
			"./opt/google/chrome/chrome",
			# Similar prefix/suffix paths that must remain intact.
			"./opt/usr/lib/debug/keep.txt",
			"./usr/lib/debug2/keep.txt",
			# Unanchored (*.a) stays for install_mask_dir().
			"./usr/lib64/libfoo.a",
			# Excluded by exact and wildcard anchored patterns.
			"./usr/lib/debug/chrome.debug",
			"./build/rootfs/dlc-scaled/sample.img",
			"./usr/lib64/sub/foo.la",
		)
		with tempfile.TemporaryDirectory() as tmp_dir:
			img = self._extract(
				tmp_dir, members,
				"*.a /usr/lib/debug\n/build/rootfs/dlc* /usr/lib*/*.la",
			)
			self.assertExists(os.path.join(img, "opt/google/chrome/chrome"))
			self.assertExists(os.path.join(img, "opt/usr/lib/debug/keep.txt"))
			self.assertExists(os.path.join(img, "usr/lib/debug2/keep.txt"))
			self.assertExists(os.path.join(img, "usr/lib64/libfoo.a"))
			self.assertNotExists(os.path.join(img, "usr/lib/debug"))
			self.assertNotExists(os.path.join(img, "build/rootfs/dlc-scaled"))
			self.assertNotExists(os.path.join(img, "usr/lib64/sub/foo.la"))

		# With a -pattern negation, tar extracts everything so install_mask_dir()
		# can apply the negation accurately.
		with tempfile.TemporaryDirectory() as tmp_dir:
			img = self._extract(
				tmp_dir,
				("./usr/lib/debug/keep.debug", "./usr/lib/debug/drop.debug"),
				"/usr/lib/debug -/usr/lib/debug/keep.debug",
			)
			self.assertExists(os.path.join(img, "usr/lib/debug/keep.debug"))
			self.assertExists(os.path.join(img, "usr/lib/debug/drop.debug"))
