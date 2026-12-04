Genesis 1/2/3/8 pose preset (including presets with multiple frames) conversion script for Genesis 9.

Installation:
	1. Copy the contents of the Content directory to your content library
	2. Go to the script in the Content Library (Scripts > n_alexandru > G9 Pose Converter), right click and select Create Custom Action and click OK.

Usage:
	1. Select a Genesis 9 figure in your scene
	2. Select a pose preset from the Smart Content or Content Library pane
	3. Run the script from Scripts > G9 Pose Converter (the custom action added in step 2 of the installation)
		- If the source figure generation can’t be detected automatically, a dialog will appear asking you to select it

Options: (hold down the key when running the script)
	- Alt (Option on macOS) will force the figure select dialog to appear
	- Ctrl (Command on macOS) will zero the G9 pose first.


Known Issues & Limitations:
	- Poses will require a little adjustment after conversion
	- The face rig with the exception of the eyes is not converted.
	- This scripts supports only .DUF files, because of this some Genesis 1 poses that come as .DSB files are not supported.

Updates:
	- 2022-12-04:
		- Fixed right toe mapping
		- Improved source figure detection
		- Convert pose control properties (fingers, toes, foot, hand)
	- 2022-12-07:
		- Corrected animation timestep

Please report any issues on Github - https://github.com/nalexandru/Daz-Scripts

