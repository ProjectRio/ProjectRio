# This module can be used in two different ways.
#
# When invoked as `cmake -P DolphinPostprocessBundle.cmake`, it fixes up an
# application folder to be standalone. It bundles all required libraries from
# the system and fixes up library IDs. Any additional shared libraries, like
# plugins, that are found under Contents/MacOS/ will be made standalone as well.
#
# When called with `include(DolphinPostprocessBundle)`, it defines a helper
# function `dolphin_postprocess_bundle` that sets up the command form of the
# module as a post-build step.

if(CMAKE_GENERATOR)
	# Being called as include(DolphinPostprocessBundle), so define a helper function.
	set(_DOLPHIN_POSTPROCESS_BUNDLE_MODULE_LOCATION "${CMAKE_CURRENT_LIST_FILE}")
	function(dolphin_postprocess_bundle target)
		# The lib folder of the Qt we built against, so the fixup copies that Qt into the bundle
		# even when another Qt (say Homebrew's) is also installed in one of the folders below.
		set(_qt_lib_dir "")
		if(Qt6_DIR)
			get_filename_component(_qt_lib_dir "${Qt6_DIR}/../.." ABSOLUTE)
		endif()
		add_custom_command(TARGET ${target} POST_BUILD
			COMMAND ${CMAKE_COMMAND} -DDOLPHIN_BUNDLE_PATH="$<TARGET_FILE_DIR:${target}>/../.."
				-DDOLPHIN_QT_LIB_DIR="${_qt_lib_dir}"
				-P "${_DOLPHIN_POSTPROCESS_BUNDLE_MODULE_LOCATION}"
		)
	endfunction()
	return()
endif()

get_filename_component(DOLPHIN_BUNDLE_PATH "${DOLPHIN_BUNDLE_PATH}" ABSOLUTE)
message(STATUS "Fixing up application bundle: ${DOLPHIN_BUNDLE_PATH}")

# Make sure to fix up any additional shared libraries (like plugins) that are
# needed.
file(GLOB_RECURSE extra_libs "${DOLPHIN_BUNDLE_PATH}/Contents/MacOS/*.dylib")

# Iterate through the list of paths in extra_libs and print each one
foreach(lib_path ${extra_libs})
    message(STATUS "Found library: ${lib_path}")
endforeach()

# BundleUtilities doesn't support DYLD_FALLBACK_LIBRARY_PATH behavior, which
# makes it sometimes break on libraries that do weird things with @rpath. Specify
# equivalent search directories until https://gitlab.kitware.com/cmake/cmake/issues/16625
# is fixed and in our minimum CMake version.
#
# Homebrew's lib folders are listed too: some Homebrew libraries name their dependencies as
# @rpath/<lib> (e.g. @rpath/libbrotlicommon.1.dylib), which fixup_bundle cannot otherwise find.
# /opt/homebrew is Homebrew on Apple silicon, /usr/local on Intel.
set(extra_dirs "/opt/homebrew/lib" "/usr/local/lib" "/lib" "/usr/lib")

# Search the Qt we built against first. Otherwise a framework one Qt library loads through
# @rpath (QtGui loads QtDBus) can be found in Homebrew's lib folder instead, mixing two Qt
# versions in one bundle.
if(DOLPHIN_QT_LIB_DIR)
	list(PREPEND extra_dirs "${DOLPHIN_QT_LIB_DIR}")
endif()

# BundleUtilities is overly verbose, so disable most of its messages
function(message)
	if(NOT ARGV MATCHES "^STATUS;")
		_message(${ARGV})
	endif()
endfunction()

include(BundleUtilities)
set(BU_CHMOD_BUNDLE_ITEMS ON)
fixup_bundle("${DOLPHIN_BUNDLE_PATH}" "${extra_libs}" "${extra_dirs}")
