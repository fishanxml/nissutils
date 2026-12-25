// Label a 5ZVS8N02 dump in Ghidra from the CSV files next to this script.
// Load the ROM at 0 as SuperH4:BE:32:default, then run from the Script Manager.
// @category Nissan
import ghidra.app.script.GhidraScript;
import ghidra.program.model.symbol.SourceType;
import java.io.*;
import java.util.*;
public class ApplyDefs extends GhidraScript {
  List<String[]> csv(String name) throws Exception {
    var out=new ArrayList<String[]>();
    try(var r=new BufferedReader(new FileReader(new File(getSourceFile().getParentFile().getAbsolutePath(),name)))){
      r.readLine(); String l;
      while((l=r.readLine())!=null){
        var f=new ArrayList<String>(); var b=new StringBuilder(); boolean q=false;
        for(char c:l.toCharArray()){ if(c=='"') q=!q; else if(c==','&&!q){f.add(b.toString()); b.setLength(0);} else b.append(c); }
        f.add(b.toString()); out.add(f.toArray(new String[0]));
      }
    }
    return out;
  }
  int n=0;
  void label(String addr,String name){
    try{ currentProgram.getSymbolTable().createLabel(toAddr(Long.decode(addr)),name.replaceAll("[^A-Za-z0-9_]+","_"),SourceType.USER_DEFINED); n++; }
    catch(Exception e){ println("skip "+addr+": "+e.getMessage()); }
  }
  public void run() throws Exception {
    var mem=currentProgram.getMemory();
    if(mem.getBlock(toAddr(0xffff0000L))==null) mem.createUninitializedBlock("RAM",toAddr(0xffff0000L),0xc000,false).setWrite(true);
    for(var r:csv("ram.csv")) if(!r[2].isEmpty()) label(r[0],r[2]);
    for(var r:csv("tables.csv")) label(r[0],"tbl_"+r[0].substring(2)+(r[3].equals("unknown")?"":"_"+r[1]));
    for(var r:csv("dtc.csv")) label(r[3],"dtcflags_"+r[1]+"_"+r[0]);
    int[] two={0x5a44,0x5a6c,0x5a94,0x5abc,0x5ae4,0x5b0c,0x5c30,0x5c58};
    String[] tn={"lookup2d_u8_8","lookup2d_u8_16","lookup2d_u16_8","lookup2d_u16_16","lookup2d_u16_32","lookup2d_u16axis_u8_16","lookup2d_u16_16b","lookup2d_u16_32b"};
    for(int i=0;i<two.length;i++) label("0x"+Integer.toHexString(two[i]),tn[i]);
    String[][] more={{"5924","uni_u8_4"},{"593c","uni_u8_8"},{"5954","uni_u8_16"},{"596c","uni_u8_32"},{"5984","uni_u16_4"},{"599c","uni_u16_8"},
      {"59b4","uni_u16_16"},{"59cc","uni_u16_32"},{"59e8","uni_u16_64"},{"5a00","uni_s8_16"},{"5c18","uni_u16_16b"},{"5e78","axis_search_u8"},
      {"5eb8","axis_search_u16"},{"5ef8","axis_search_u8x4"},{"5f3c","axis_search_u8x16"},{"5c80","interpolate"},{"5cb0","interp3d_u8"},
      {"5d08","interp3d_u8_flag7"},{"5d80","interp3d_u16"},{"568c","lookup3d_u8_4x4"},{"5704","lookup3d_u8_4x4_x4"},{"573c","lookup3d_u8_8x8"},
      {"5770","lookup3d_u8_8x8_x4"},{"57a8","lookup3d_u8_16x16"},{"57dc","lookup3d_u8_16x16_x4"},{"5814","lookup3d_flag7_16x16"},
      {"584c","lookup3d_u16_8x8"},{"5880","lookup3d_u16_16x16"},{"58b4","lookup3d_u16_16x16_x16"},{"58f0","lookup3d_u8_16x16_ffskip"},
      {"5ba8","lookup3d_u16_16x16b"},{"5bdc","lookup3d_u16_16x16b_x16"},{"1954c","obd_mode01_handler"},{"2c0a4","ignition_map_lookup"},{"2bc62","ignition_advance_final"}};
    for(var m:more) label("0x"+m[0],m[1]);
    println("labels created: "+n);
  }
}
