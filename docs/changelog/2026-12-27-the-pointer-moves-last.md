# 2026-12-27 — The native app gets its installers, and the pointer moves last

Spec C's C7-01 let the launcher test a new version at the first click and write the pointer back when it failed. That needs three things
nobody else needs: which version was before, whether this one was tested already, and a window for the minute a pupil waits. Under Program
Files the launcher may not write at all, so the spec had a second way for that. Now the installer tests the new version on the PC and moves the
pointer afterwards, for both: a version that does not work never becomes the one that starts, and there is nothing to put back. An installation that
is cut off leaves the old line, because the line is written last and in one step.

What the first trial on GitHub's Windows showed (run 52175886236): the tag detector's library did not load in the self-test, though the detector
works in the app. Its neighbours lie in a folder that its package names when it is imported, and the test had loaded the file by itself. The
package is imported first now.

Half of the two package folders were libraries to link against and headers: `dnnl.lib` of torch alone has 697 MB. Nothing that runs opens one.

GitHub's machine has Visual Studio, and with it the C++ runtime every package of the app asks for by name. So a green run there says nothing about
a pupil's PC; the import table of every program is read instead.
