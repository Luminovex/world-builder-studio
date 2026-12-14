extends RefCounted

const N = 1025
const AREA = N*N
const MID = 512
const PALETTE = [Color("a8b681"),Color("32654c"),Color("77955c"),Color("799d56"),
	Color("bf9340"),Color("72965c"),Color("bab2a2"),Color("d4c9b5"),Color("409ea7"),Color("f5efdf")]
var heights = PackedFloat32Array()
var biomes = PackedByteArray()
var roads = PackedByteArray()
var filled = PackedByteArray()
var bounds = []
var synthetic = 0
var stretch = 1.0

var dense = PackedByteArray()
var side = 1025
var factor = 1
var base = PackedFloat32Array()
var detail_noise = FastNoiseLite.new()

func read_map(path):
	if path=="":
		return false
	var f = FileAccess.open(path, FileAccess.READ)
	if not f or f.get_length() > 4097*4097*4+1024:
		return false
	var meta = JSON.parse_string(f.get_line())
	if not meta is Dictionary or meta.get("wbs") != 1:
		return false
	if not meta.get("size",1025.0) in [1025.0,2049.0,4097.0]:
		return false
	side=int(meta.get("size",1025))
	if f.get_length()-f.get_position()!=side*side*4:
		return false
	factor=mini(factor,(side-1)/1024)
	var box = meta.get("bounds")
	if not box is Array or box.size()!=4:
		return false
	for value in box:
		if not value is float or not is_finite(value) or abs(value)>180:
			return false
	if box[0]>=box[2] or box[1]>=box[3] or box[1]<-90 or box[3]>90:
		return false
	bounds = box
	stretch = max(0.2,cos(deg_to_rad((box[1]+box[3])*0.5)))
	dense=f.get_buffer(side*side*4)
	biomes.resize(AREA)
	roads.resize(AREA)
	filled.resize(AREA)
	heights.resize(AREA)
	var noise = FastNoiseLite.new()
	noise.frequency = .012
	for i in AREA:
		var src=(i/N*side+i%N)*((side-1)/1024)
		var h = dense.decode_u16(src*2)
		biomes[i]=dense[side*side*2+src]
		roads[i]=dense[side*side*3+src]
		var k = biomes[i]
		if k==255:
			heights[i] = -2
		elif k>8 or (h>9000 and h!=65535):
			return false
		else:
			if h==65535 or k==0:
				filled[i] = 1
				synthetic += 1
				if h==65535:
					h = int(300*abs(noise.get_noise_2d(i%N,i/N)))
			heights[i] = .7+float(h)*.0075
	# Suppress isolated peaks, while keeping coast and land boundaries intact.
	var raw_h = heights.duplicate()
	for z in range(1,1024):
		for x in range(1,1024):
			var i = z*N+x
			if raw_h[i]>0:
				heights[i]=max(.35,(4*raw_h[i]+raw_h[i-1]+raw_h[i+1]+raw_h[i-N]+raw_h[i+N])*.125)
	base=heights.duplicate()
	return true

func island(key):
	detail_noise.seed=key
	detail_noise.frequency=.62
	var noise = FastNoiseLite.new()
	noise.seed = key
	noise.frequency = .004
	noise.fractal_octaves = 6
	var climate = FastNoiseLite.new()
	climate.seed = key+32
	climate.frequency = .009
	heights.resize(AREA)
	biomes.resize(AREA)
	roads.resize(AREA)
	filled.resize(AREA)
	for z in N:
		var river = 480+90*sin(z*.017)+38*sin(z*.039)+key%50
		for x in N:
			var i = z*N+x
			var u = Vector2(x-MID,z-MID).length()/460
			var n = noise.get_noise_2d(x,z)
			var t = climate.get_noise_2d(x,z)
			var h = (1-u)*37 + 53*n-5
			var lake = Vector2(x-645,z-645).length()+12*t
			h = min(h,(abs(x-river)-4)*.54,(lake-57)*.52)
			heights[i] = max(-5,h)
			var k = 255
			if h>0:
				k = 9 if h>56 else 6 if h>39 else 4 if h<2 or t<-.42 else 1 if t>0 else 3
				if x<310 and z>450 and h<17:
					k = 4 if x>235 else 6
				for town in [Vector2(340,420),Vector2(650,390),Vector2(405,630),Vector2(715,540)]:
					if Vector2(x,z).distance_squared_to(town)<(1150 if town.x==340 else 400):
						k = 7
				if abs(z-420+30*sin(x*.016))<2 or abs(x-350+35*sin(z*.021))<2 or abs(z-620-20*sin(x*.02))<1.3:
					roads[i]=1
			biomes[i] = k

func sample(x,z):
	var u=clampi(floori(x),0,1023)
	var v=clampi(floori(z),0,1023)
	var i=v*N+u
	var a=x-u
	var b=z-v
	var y=lerpf(lerpf(heights[i],heights[i+1],a),lerpf(heights[i+N],heights[i+N+1],a),b)
	if dense.is_empty():
		return y+detail_noise.get_noise_2d(x,z)*minf(1.1,maxf(0,y*.11))
	var stride=(side-1)/1024
	var j=roundi(z*stride)*side+roundi(x*stride)
	var h=dense.decode_u16(j*2)
	var was=lerpf(lerpf(base[i],base[i+1],a),lerpf(base[i+N],base[i+N+1],a),b)
	if h>9000 or dense[side*side*2+j]==255 or y<=0:
		return y
	return y+(.7+h*.0075-was)*.78

func at(x,z):
	return heights[clampi(z,0,1024)*N+clampi(x,0,1024)]

func point(x,z):
	return Vector3((x-MID)*stretch,at(x,z),z-MID)

func color(i, show_fill):
	if biomes[i]==255:
		return Color("306878")
	if show_fill and filled[i]:
		return Color("e97cd7")
	if roads[i]:
		return Color("ffdf9f")
	var c = PALETTE[biomes[i]]
	var swirl = sin(float(i%N)*6.74+float(i/N)*21.319)*.021
	return c.lightened(swirl+clamp(heights[i]/165.0,0,.28))

func tile(ox,oz,step,show_fill):
	var verts = PackedVector3Array()
	var normals = PackedVector3Array()
	var colors = PackedColorArray()
	var indices = PackedInt32Array()
	var count = roundi(128.0/step)+1
	indices.resize((count-1)*(count-1)*6)
	var idx_pos=0
	for row in count:
		var z=oz+row*step
		for col in count:
			var x=ox+col*step
			var a = verts.size()
			if step>=1:
				verts.append(point(x,z))
				normals.append(Vector3((at(x-1,z)-at(x+1,z))/stretch,2,at(x,z-1)-at(x,z+1)).normalized())
			else:
				var p=Vector3((x-MID)*stretch,sample(x,z),z-MID)
				verts.append(p)
				var dx=(p.y-verts[a-1].y) if col else 0.
				var dz=(p.y-verts[a-count].y) if row else 0.
				normals.append(Vector3(-dx/stretch,step,-dz).normalized())
			var tint=color(roundi(z)*N+roundi(x),show_fill)
			if step<1 and not dense.is_empty():
				var stride=(side-1)/1024
				var j=roundi(z*stride)*side+roundi(x*stride)
				if dense[side*side*3+j]:
					tint=Color("ffdf9f")
			colors.append(tint)
			if x>ox and z>oz:
				indices[idx_pos]=a-count-1
				indices[idx_pos+1]=a-count
				indices[idx_pos+2]=a
				indices[idx_pos+3]=a-count-1
				indices[idx_pos+4]=a
				indices[idx_pos+5]=a-1
				idx_pos+=6
	# Skirts conceal gaps at transitions between mesh resolutions.
	for edge in 4:
		for j in count:
			var idx = [j,count*(count-1)+j,j*count,(j+1)*count-1][edge]
			var a = verts.size()
			for v in [verts[idx],verts[idx]-Vector3.UP*7]:
				verts.append(v)
				normals.append(normals[idx])
				colors.append(colors[idx])
			if j:
				indices.append_array(PackedInt32Array([a-2,a-1,a,a,a-1,a+1]))
	var data = []
	data.resize(Mesh.ARRAY_MAX)
	data[Mesh.ARRAY_VERTEX] = verts
	data[Mesh.ARRAY_NORMAL] = normals
	data[Mesh.ARRAY_COLOR] = colors
	data[Mesh.ARRAY_INDEX] = indices
	var mesh = ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES,data)
	return mesh

func paint(x,z,radius,tool):
	for v in range(max(0,z-radius),min(N,z+radius+1)):
		for u in range(max(0,x-radius),min(N,x+radius+1)):
			var weight = 1.0-Vector2(x-u,z-v).length()/radius
			if weight<=0:
				continue
			var i = v*N+u
			match tool:
				1,2:
					heights[i] += (4 if tool==1 else -4)*weight
					if heights[i]>0 and biomes[i]==255:
						biomes[i]=3
				3: roads[i]=1
				4: biomes[i]=1
				5: biomes[i]=7
				6:
					heights[i]=-1
					biomes[i]=255
					roads[i]=0
				7:
					biomes[i]=3
					roads[i]=0

func raster(height_only,res):
	if height_only and res>=2048 and factor>1:
		var stride=mini(factor,res/1024)
		var count=1024*stride+1
		var raw=PackedFloat32Array()
		raw.resize(count*count)
		for y in count:
			for x in count:
				raw[y*count+x]=clampf((sample(float(x)/stride,float(y)/stride)+5)/300,0,1)
		return Image.create_from_data(count,count,false,Image.FORMAT_RF,raw.to_byte_array())
	var data = PackedByteArray()
	data.resize(AREA*(4 if height_only else 3))
	for i in AREA:
		if height_only:
			data.encode_float(i*4,clampf((heights[i]+5)/300,0,1))
		else:
			var c = color(i,false) if heights[i]>0 else Color("276c82")
			data[i*3]=c.r8
			data[i*3+1]=c.g8
			data[i*3+2]=c.b8
	return Image.create_from_data(N,N,false,Image.FORMAT_RF if height_only else Image.FORMAT_RGB8,data)
