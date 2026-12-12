# Site-qualified vehicle identity

Map each vehicle's **Angesteckt-Reading** to an HA binary sensor that combines this wallbox's fresh connected signal, that vehicle's AC-coupler status and its `device_tracker` zone. A generic cloud plugged-in reading alone does not identify a particular wallbox. An example qualifies a family car only when its tracker is `home` for this HA installation and its coupler confirms both ends connected. A second home/zone must not qualify it here.

In the inspected Mercedes adapter, AC coupler enum **0 means plugged at both ends**, 1 means plugged at the car end only, 2 means unplugged, and 3/4 mean unknown/error. Check the installed adapter's enum documentation rather than assuming that 2 means connected. Preserve unknown/unavailable as unavailable; do not turn a missing signal into false.

Where the owner explicitly defines a third vehicle as fallback, qualify it only while this wallbox reports connected and all primary vehicles' signals are known and exclude them at this site. Unknown primary identity/location must not silently become the fallback vehicle. If both primary identities qualify, AUTO remains ambiguous. An unavailable fallback SOC is no SOC source, not a guessed percentage.

Refresh derived identity from real wallbox/source events. Preserve the underlying source time and check source age; merely adding a current timestamp to stale cloud data is unsuitable. The private site package and real entity names belong in that installation's README, outside the public repository.

AUTO displays the resolved vehicle before starting and binds target-SOC edits to its individual saved target. An owned session locks the selected source. Selecting a different vehicle requires a confirmed stop.
