--###########################################################
--# Ninja Ripper 2 3ds Max importer
--###########################################################
msScriptDir = pathConfig.removePathLeaf(getSourceFileName()) as string
msScriptDir = msScriptDir + "\\import_nr\\"
msScriptDir = substituteString msScriptDir "\\" "/"

src = "
import os
import sys
sys.dont_write_bytecode = True
" + 
"scriptDir = \"" + msScriptDir + "\"
" +
"sys.path.append(scriptDir) if scriptDir not in sys.path else sys.path
import nr3dsimpmain
nr3dsimpmain.mainImport(False)
"

python.Execute src
