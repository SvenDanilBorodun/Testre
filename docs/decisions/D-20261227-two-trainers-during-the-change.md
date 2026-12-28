---
id: D-20261227-two-trainers-during-the-change
date: 2026-12-27
status: accepted
decided-by: conductor
title: While a release changes the trainer image, the API accepts the earlier trainer beside the new one
supersedes:
superseded-by:
amends:
amended-by:
---

# While a release changes the trainer image, the API accepts the earlier trainer beside the new one

## Context
Every training host sends the hash of the `training_handler.py` it runs, and the API refuses any but its own as `wrong_image`, so that a stale image never trains. Both
sides are deployed apart: a merge to `main` deploys the API at once, the trainer image comes with a tag, twenty minutes later at the earliest. Measuring where
the recordings begin (`training_handler.py::_prepare_statistics`) changes the handler: merged as it was, no school could have trained from the merge until the release was through.

## Options
- **Merge and tag together, and leave the merge's own deploy unapproved.** No code; it rests on one person not pressing what they press every day. The pods that start at the moment of the change lose an attempt.
- **Two hashes for the time of the change.** One constant, one condition. A training on the earlier image during that time is a training as it is today.
- **Take the handler's hash out of the check.** Then nobody notices a forgotten image any more.

## Decision
The conductor, 2026-12-27: „Yes to the two hashes“. `routes/training_worker.py::EARLIER_HANDLER_SHA256` names the handler of v3.0.1 beside the generated one. Allowed because
the two handlers speak the same words to the API and carry the same training lock; a third hash, or the earlier handler with another lock, is refused as before. Shown with
the real worker code of both versions against the routes: whole trainings, and one that begins on the one image and ends on the other, both ways round.

## Consequences
- The branch can be merged without a change for any school; what schools get changes with the release that builds the image, and that is the owner's word.
- **It goes again with the first change after that release is live.** Until then it keeps the way back short: the earlier image by its variable alone, no older API.
  `test_the_earlier_trainer_goes_again` turns red at the version bump that follows the release.
- **A handler that changes again before that must name the one production runs then**, else the API refuses every pod until the next tag.
  `test_a_handler_that_changes_again_names_the_one_in_production_first` turns red at each change of the handler and says so.
- The next change of the handler may do the same with its own predecessor, when the same two things hold: the words to the API and the lock are unchanged.
