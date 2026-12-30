import os

# Keyboard tests need their window to have the focus, which a desktop does not reliably give to a test process (and
# which anything else that the user does can take away). The offscreen platform does, and shows no windows.
# Set QT_QPA_PLATFORM to run on a real one, eg cocoa or xcb.
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
