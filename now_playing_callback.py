from pprint import pprint

import pywinctl as pwc

wdw = pwc.getWindowsWithTitle("Spotify Premium")[0]

def changedTitleCB(title):
	print(title)

wdw.watchdog.start(changedTitleCB=changedTitleCB)

while True:
	pass