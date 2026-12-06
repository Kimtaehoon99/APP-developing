package kr.nurselounge

import android.graphics.BitmapFactory
import android.os.Bundle
import android.content.Intent
import androidx.core.net.toUri
import android.util.Base64
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.compose.setContent
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONArray
import org.json.JSONObject
import java.net.URLEncoder
import java.time.LocalDate

private val Mint = Color(0xFF087F79)
private val Ink = Color(0xFF193334)
private val Canvas = Color(0xFFF3F7F6)
private val Soft = Color(0xFFDFEFEB)
private val BoardNames = linkedMapOf("career" to "취업 상담", "stories" to "취업 후기", "bullying" to "태움 신고·상담", "student" to "실습·국가고시", "newgrad" to "신규 간호사 적응", "shift" to "교대근무·커리어")
private fun json(vararg pairs: Pair<String, Any>): JSONObject = JSONObject().apply { pairs.forEach { put(it.first,it.second) } }
private fun JSONArray.objects(): List<JSONObject> = (0 until length()).map { getJSONObject(it) }
private fun encoded(s: String) = URLEncoder.encode(s,"UTF-8")

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme(colorScheme = lightColorScheme(primary=Mint, secondary=Mint, background=Canvas, surface=Color.White, onSurface=Ink)) {
                LoungeApp()
            }
        }
    }
}

@Composable private fun LoungeApp() {
    val context = LocalContext.current
    var user by remember { mutableStateOf<JSONObject?>(null) }
    var page by remember { mutableStateOf("홈") }
    var board by remember { mutableStateOf("") }
    var posts by remember { mutableStateOf(emptyList<JSONObject>()) }
    var hospitals by remember { mutableStateOf(emptyList<JSONObject>()) }
    var hospital by remember { mutableStateOf<JSONObject?>(null) }
    var reviews by remember { mutableStateOf(JSONObject()) }
    var post by remember { mutableStateOf<JSONObject?>(null) }
    var comments by remember { mutableStateOf(emptyList<JSONObject>()) }
    var queue by remember { mutableStateOf(JSONObject()) }
    var placements by remember { mutableStateOf(emptyList<JSONObject>()) }
    var campaigns by remember { mutableStateOf(emptyList<JSONObject>()) }
    var newCampaign by remember { mutableStateOf(false) }
    var placementError by remember { mutableStateOf("") }
    var proof by remember { mutableStateOf<ByteArray?>(null) }
    var requests by remember { mutableStateOf(emptyList<JSONObject>()) }
    var activeRequests by remember { mutableStateOf(0) }
    val busy = activeRequests > 0
    var message by remember { mutableStateOf("") }
    var composePost by remember { mutableStateOf(false) }
    var composeReview by remember { mutableStateOf(false) }
    var reportTarget by remember { mutableStateOf<Pair<String,Int>?>(null) }
    var confirmDelete by remember { mutableStateOf(false) }
    var search by remember { mutableStateOf("") }
    var region by remember { mutableStateOf("") }
    var coverage by remember { mutableStateOf("") }
    var alive by remember { mutableStateOf(true) }
    DisposableEffect(Unit) { onDispose { alive=false } }
    fun request(path: String, method: String = "GET", data: JSONObject? = null, onError: ((String)->Unit)? = null, next: (JSONObject)->Unit = {}) {
        activeRequests++
        message = ""
        Api.call(path,method,data) { result ->
            if (alive) {
                activeRequests--
                result.onSuccess(next).onFailure {
                    val error = it.message ?: "연결을 확인해주세요"
                    if (onError != null) onError(error) else message = error
                }
            }
        }
    }
    fun loadPosts(target: String = board, query: String = "") {
        request("/posts?board=${encoded(target)}&q=${encoded(query)}") { posts=it.getJSONArray("posts").objects() }
    }
    fun loadHospitals() {
        request("/hospitals?q=${encoded(search)}&region=${encoded(region)}") {
            hospitals=it.getJSONArray("hospitals").objects(); coverage=it.getString("coverage")
        }
    }
    fun loadReviews() { hospital?.let { h -> request("/hospitals/${h.getString("id")}/reviews") { reviews=it } } }
    fun refreshMe() { request("/me") { user=it.getJSONObject("user"); requests=it.getJSONArray("verifications").objects() } }
    val verified = user?.optString("status")=="verified"
    LaunchedEffect(page,verified,board) {
        if (verified) when(page) {
            "홈","게시판" -> { loadPosts(); if(page=="홈") request("/placements"){placements=it.getJSONArray("placements").objects()} }
            "병원" -> loadHospitals()
            "내 정보" -> refreshMe()
            "운영" -> { request("/admin/queue") { queue=it }; request("/admin/placements"){campaigns=it.getJSONArray("placements").objects()} }
        }
    }
    BackHandler(enabled = post!=null || hospital!=null || composePost || composeReview || page!="홈") {
        when {
            composePost -> composePost=false
            composeReview -> composeReview=false
            post!=null -> post=null
            hospital!=null -> hospital=null
            else -> page="홈"
        }
    }
    Scaffold(
        containerColor=Canvas,
        topBar={ Column(Modifier.background(Color.White).statusBarsPadding().padding(horizontal=22.dp,vertical=14.dp)) {
            Row(verticalAlignment=Alignment.CenterVertically) {
                Surface(color=Mint,shape=RoundedCornerShape(12.dp)) { Text("RN",color=Color.White,fontWeight=FontWeight.ExtraBold,modifier=Modifier.padding(10.dp)) }
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) { Text("라운지",fontSize=22.sp,fontWeight=FontWeight.Bold); Text("간호의 모든 순간, 함께",fontSize=11.sp,color=Color.Gray) }
                if (user!=null) Pill(if (verified) "인증 멤버" else "인증 대기")
            }
            if (busy) LinearProgressIndicator(Modifier.fillMaxWidth().padding(top=10.dp))
        }},
        bottomBar={ if (verified) NavigationBar(containerColor=Color.White) {
            listOf("홈" to "⌂","게시판" to "▤","병원" to "✚","내 정보" to "○").forEach { (label,icon) ->
                NavigationBarItem(selected=page==label,onClick={ page=label; post=null; hospital=null; search=""; board="" },icon={ Text(icon,fontSize=22.sp) },label={Text(label)})
            }
        } }
    ) { padding ->
        Column(Modifier.padding(padding).fillMaxSize()) {
            if (message.isNotBlank()) Surface(color=Color(0xFFFFECE5),modifier=Modifier.fillMaxWidth().clickable { message="" }) {
                Text(message,modifier=Modifier.padding(14.dp),color=Color(0xFF8C3D27))
            }
            if (user==null) {
                LoginPanel(busy) { email,password,nickname,role,register,consent ->
                    request(if(register) "/auth/register" else "/auth/login","POST",json("email" to email,"password" to password,"nickname" to nickname,"role" to role,"consent" to consent)) {
                        Api.token=it.getString("token"); user=it.getJSONObject("user"); page="홈"
                        refreshMe()
                    }
                }
            } else if (!verified) {
                VerificationPanel(user!!,requests,busy,onRefresh={refreshMe()},onDelete={confirmDelete=true},onLogout={request("/auth/logout","POST",json()){Api.token=""; user=null}},onSubmit={org,evidence ->
                    request("/verification","POST",json("organization" to org,"evidence" to Base64.encodeToString(evidence,Base64.NO_WRAP),"consent" to true)) { message="인증이 접수되었습니다. 운영자 검토 후 이용할 수 있어요."; refreshMe() }
                })
            } else if (post!=null) {
                val item=post!!
                LazyColumn(contentPadding=PaddingValues(20.dp),verticalArrangement=Arrangement.spacedBy(12.dp)) {
                    item { TextButton(onClick={post=null}) {Text("‹ 목록으로")} }
                    item { Tile {
                        Pill(BoardNames[item.getString("board")] ?: "게시판")
                        Text(item.getString("title"),fontSize=24.sp,fontWeight=FontWeight.Bold)
                        Text("${item.getString("nickname")} · ${if(item.getString("role")=="nurse") "현직자" else "학생"}",color=Color.Gray,fontSize=12.sp)
                        Text(item.getString("body"),lineHeight=26.sp)
                        if(item.getString("status")!="published") Text("운영자 검토 상태: ${item.getString("status")}",color=Mint)
                        Row {
                            TextButton(onClick={request("/posts/${item.getInt("id")}/like","POST",json()){ message=if(it.getBoolean("liked")) "추천했어요" else "추천을 취소했어요" }}){Text("♡ 추천")}
                            TextButton(onClick={reportTarget="post" to item.getInt("id")}){Text("신고")}
                            if(item.getInt("author")!=user!!.getInt("id")) TextButton(onClick={request("/blocks","POST",json("user_id" to item.getInt("author"))){post=null; loadPosts(); message="차단했습니다"}}){Text("작성자 차단")}
                            else TextButton(onClick={request("/posts/${item.getInt("id")}","DELETE"){post=null; loadPosts()}}){Text("삭제")}
                        }
                    } }
                    item { SectionTitle("함께 나누는 이야기", "댓글 ${comments.size}") }
                    items(comments,key={it.getInt("id")}) { comment -> Tile {
                        Text(comment.getString("nickname"),fontWeight=FontWeight.Bold,fontSize=13.sp)
                        Text(comment.getString("body"))
                        Row {
                            TextButton(onClick={reportTarget="comment" to comment.getInt("id")}){Text("신고")}
                            if(comment.getInt("author")!=user!!.getInt("id")) TextButton(onClick={request("/blocks","POST",json("user_id" to comment.getInt("author"))){request("/posts/${item.getInt("id")}/comments"){comments=it.getJSONArray("comments").objects()}}}){Text("작성자 차단")}
                        }
                    } }
                    if(item.getString("status")=="published") item { CommentComposer(busy) { body -> request("/posts/${item.getInt("id")}/comments","POST",json("body" to body)){request("/posts/${item.getInt("id")}/comments"){comments=it.getJSONArray("comments").objects()}} } }
                }
            } else if (hospital!=null) {
                val h=hospital!!
                LazyColumn(contentPadding=PaddingValues(20.dp),verticalArrangement=Arrangement.spacedBy(14.dp)) {
                    item { TextButton(onClick={hospital=null}){Text("‹ 병원 목록")}; Text(h.getString("name"),fontSize=25.sp,fontWeight=FontWeight.Bold); Text("${h.getString("region")} · ${h.getString("university")}",color=Mint) }
                    item { Tile {
                        Text("현장의 목소리로 보는 병원",fontWeight=FontWeight.Bold)
                        Text("병원 리뷰는 인증된 현직자만 작성할 수 있어요. 환자·동료의 이름, 부서 등 식별 가능한 정보는 제외해주세요.",fontSize=13.sp)
                        Button(onClick={composeReview=true},enabled=user!!.getString("role")=="nurse"){Text(if(user!!.getString("role")=="nurse") "리뷰·연봉 작성" else "현직자 인증 후 작성 가능")}
                    } }
                    item { SectionTitle("연차별 연봉", "세전 · 만원/년") }
                    item { Text(reviews.optString("salary_notice","불러오는 중"),fontSize=12.sp,color=Color.Gray) }
                    val salaries=reviews.optJSONArray("salaries")?.objects() ?: emptyList()
                    if(salaries.isEmpty()) item { EmptyCard("아직 공개할 수 있는 연봉 표본이 없어요", "같은 연차·연도·급여기준으로 3건 이상 모이면 공개됩니다.") }
                    items(salaries) { salary -> Tile {
                        Text("${salary.getInt("experience")}년차 · ${salary.getInt("salary_year")}년 · ${if(salary.getString("salary_basis")=="base") "기본급" else "수당·상여 포함 총액"}",fontWeight=FontWeight.Bold)
                        Text("평균 ${salary.getInt("average")}만 원",fontSize=23.sp,color=Mint,fontWeight=FontWeight.Bold)
                        Text("${salary.getInt("low")}~${salary.getInt("high")}만 원 · ${salary.getInt("samples")}명",fontSize=12.sp)
                    } }
                    item { SectionTitle("병원 리뷰", "자가보고 경험") }
                    val entries=reviews.optJSONArray("reviews")?.objects() ?: emptyList()
                    if(entries.isEmpty()) item { EmptyCard("첫 번째 리뷰를 기다리고 있어요", "실제 리뷰나 급여 데이터를 임의로 채우지 않았습니다.") }
                    items(entries,key={it.getInt("id")}) { review -> Tile {
                        Row { Pill("현직자 인증"); Spacer(Modifier.weight(1f)); Text("★ ${review.getInt("rating")}.0",color=Mint) }
                        Text("${review.getInt("experience")}년차 · ${review.getInt("salary_year")}년 기준",fontSize=12.sp,color=Color.Gray)
                        Text(review.getString("body"),lineHeight=25.sp)
                        Row {
                            TextButton(onClick={reportTarget="review" to review.getInt("id")}){Text("리뷰 신고")}
                            if(review.optBoolean("is_mine")) TextButton(onClick={request("/reviews/${review.getInt("id")}","DELETE"){loadReviews()}}){Text("삭제")}
                            else TextButton(onClick={request("/reviews/${review.getInt("id")}/block-author","POST",json()){loadReviews();message="작성자를 차단했습니다"}}){Text("작성자 차단")}
                        }
                    } }
                }
            } else when(page) {
                "홈","게시판" -> LazyColumn(contentPadding=PaddingValues(20.dp),verticalArrangement=Arrangement.spacedBy(14.dp)) {
                    if(page=="홈") item {
                        Surface(color=Mint,shape=RoundedCornerShape(26.dp)) { Column(Modifier.fillMaxWidth().padding(24.dp),verticalArrangement=Arrangement.spacedBy(12.dp)) {
                            Text("NURSE TO NURSE",fontSize=11.sp,color=Color(0xFFA8E1D2),letterSpacing=2.sp)
                            Text("우리의 이야기가\n더 나은 내일로.",fontSize=29.sp,lineHeight=38.sp,fontWeight=FontWeight.Bold,color=Color.White)
                            Text("실습의 첫날부터, 다음 커리어까지\n인증된 동료들과 나누는 솔직한 이야기",color=Color.White,fontSize=13.sp,lineHeight=21.sp)
                        } }
                    }
                    item { SectionTitle(if(board.isEmpty()) "라운지 이야기" else BoardNames[board] ?: "게시판", "글쓰기 ＋") { composePost=true } }
                    item { Column(verticalArrangement=Arrangement.spacedBy(6.dp)) {
                        Row(horizontalArrangement=Arrangement.spacedBy(6.dp)) { FilterChip(selected=board=="",onClick={board=""},label={Text("전체")}); BoardNames.entries.take(2).forEach { (key,label)->FilterChip(selected=board==key,onClick={board=key},label={Text(label)}) } }
                        BoardNames.entries.drop(2).chunked(2).forEach { row -> Row(horizontalArrangement=Arrangement.spacedBy(6.dp)) {row.forEach {(key,label)-> FilterChip(selected=board==key,onClick={board=key},label={Text(label)})}} }
                    } }
                    if(page=="게시판") item { SearchBox(search,{search=it},{loadPosts(board,search)},"제목·내용 검색") }
                    if(board=="bullying") item { Tile { Text("안전한 상담 공간",fontWeight=FontWeight.Bold,color=Mint); Text("접수한 글은 운영자 검토 전까지 본인과 운영자에게만 보입니다. 공식 신고기관으로 자동 전달되지 않습니다.",fontSize=13.sp) } }
                    if(posts.isEmpty() && !busy) item { EmptyCard("아직 이야기가 없어요", "첫 이야기를 나눠주세요.") }
                    items(posts,key={it.getInt("id")}) { item -> PostCard(item) {
                        post=item; comments=emptyList(); request("/posts/${item.getInt("id")}/comments"){comments=it.getJSONArray("comments").objects()}
                    } }
                    items(placements,key={"placement-"+it.getInt("id")}) { placement -> Tile {
                        Pill(if(placement.getString("kind")=="job") "유료 채용 공고" else "광고 · 스폰서")
                        Text(placement.getString("title"),fontSize=19.sp,fontWeight=FontWeight.Bold)
                        Text(placement.getString("body"),fontSize=13.sp)
                        Text(placement.getString("sponsor"),fontSize=12.sp,color=Color.Gray)
                        OutlinedButton(onClick={request("/placements/${placement.getInt("id")}/click","POST",json()){response ->
                            runCatching { context.startActivity(Intent(Intent.ACTION_VIEW,response.getString("url").toUri())) }.onFailure { message="링크를 열 수 없습니다" }
                        }}){Text("외부 상세 페이지 보기 ↗")}
                    } }
                    if(placements.isEmpty()) item { SponsorCard() }
                    if(page=="홈" && placements.none{it.getString("kind")=="job"}) item { Tile { Pill("채용 공고 모집"); Text("다음 커리어를 찾는 곳",fontWeight=FontWeight.Bold,fontSize=20.sp); Text("검토된 병원 채용 공고를 준비하고 있어요. 현재 등록된 유료 공고는 없습니다.",fontSize=13.sp) } }
                }
                "병원" -> LazyColumn(contentPadding=PaddingValues(20.dp),verticalArrangement=Arrangement.spacedBy(12.dp)) {
                    item { Text("병원 탐색",fontSize=27.sp,fontWeight=FontWeight.Bold); Text("동료의 경험을 바탕으로, 나에게 맞는 곳",fontSize=13.sp,color=Color.Gray) }
                    item { SearchBox(search,{search=it},{loadHospitals()},"병원명·대학교 검색") }
                    item { RegionSelector(region){ region=it; loadHospitals() } }
                    item { Text(coverage,fontSize=12.sp,color=Color(0xFF916019)); Text("조회된 병원 ${hospitals.size}곳 · 부속·협력병원 포함",fontSize=12.sp,color=Color.Gray) }
                    items(hospitals,key={it.getString("id")}) { h -> Card(onClick={hospital=h; reviews=JSONObject(); loadReviews()},colors=CardDefaults.cardColors(containerColor=Color.White),shape=RoundedCornerShape(20.dp)) {
                        Column(Modifier.padding(19.dp),verticalArrangement=Arrangement.spacedBy(8.dp)) {
                            Row { Pill(h.getString("region")); Spacer(Modifier.weight(1f)); Text("리뷰 ${h.getInt("review_count")}",fontSize=12.sp,color=Color.Gray) }
                            Text(h.getString("name"),fontSize=18.sp,fontWeight=FontWeight.Bold)
                            Text(h.getString("university"),fontSize=12.sp,color=Color.Gray)
                        }
                    } }
                    if(hospitals.isEmpty() && !busy) item { EmptyCard("검색 결과가 없어요", "지역이나 검색어를 바꿔주세요.") }
                }
                "내 정보" -> LazyColumn(contentPadding=PaddingValues(20.dp),verticalArrangement=Arrangement.spacedBy(16.dp)) {
                    item { Text("내 라운지",fontSize=27.sp,fontWeight=FontWeight.Bold) }
                    item { Tile {
                        Pill("인증된 ${if(user!!.getString("role")=="nurse") "현직 간호사" else if(user!!.getString("role")=="admin") "운영자" else "간호학생"}")
                        Text(user!!.getString("nickname"),fontSize=25.sp,fontWeight=FontWeight.Bold)
                        Text("인증정보는 게시글에 표시되지 않아요. 닉네임 활동은 운영자에게까지 익명인 것은 아닙니다.",fontSize=13.sp)
                    } }
                    item { Tile { Text("함께 지키는 라운지",fontWeight=FontWeight.Bold); Text("환자·동료의 식별정보, 허위사실, 개인정보 유출은 금지합니다. 신고된 콘텐츠는 운영자가 검토합니다.\n\n인증 이미지는 승인·반려 즉시 삭제하며 미검토 자료는 최대 7일 보관합니다. 앱은 정부·병원 공식 신고 창구가 아닙니다.",fontSize=13.sp,lineHeight=23.sp) } }
                    if(user!!.getString("role")=="admin") item { Button(onClick={page="운영"}){Text("운영자 검토함") } }
                    item { OutlinedButton(onClick={request("/auth/logout","POST",json()){Api.token=""; user=null; posts=emptyList(); hospital=null; post=null; board=""}},modifier=Modifier.fillMaxWidth()){Text("로그아웃")} }
                    item { TextButton(onClick={confirmDelete=true}){Text("계정 및 작성 데이터 삭제",color=Color(0xFF9C4439))} }
                }
                "운영" -> LazyColumn(contentPadding=PaddingValues(20.dp),verticalArrangement=Arrangement.spacedBy(14.dp)) {
                    item { TextButton(onClick={page="내 정보"}){Text("‹ 내 정보")}; Text("운영자 검토함",fontSize=25.sp,fontWeight=FontWeight.Bold) }
                    item { SectionTitle("광고·채용 운영", "등록 ＋"){newCampaign=true}; Text("직접 계약한 구좌를 등록합니다. 입력한 계약금액은 기록용이며 자동 청구·결제하지 않습니다.",fontSize=12.sp,color=Color.Gray) }
                    items(campaigns) { c -> Tile {
                        Text("${c.getString("title")} · ${if(c.getInt("active")==1) "등록" else "중단"}",fontWeight=FontWeight.Bold)
                        Text("${c.getString("sponsor")} · 계약금액 ${c.getInt("fee")}원 · 링크 클릭 ${c.getInt("clicks")}건",fontSize=12.sp)
                        TextButton(onClick={request("/admin/placements/${c.getInt("id")}","DELETE"){request("/admin/placements"){campaigns=it.getJSONArray("placements").objects()}}}){Text("노출 중단")}
                    } }
                    item { Text("인증 검토",fontWeight=FontWeight.Bold) }
                    val pending=queue.optJSONArray("verifications")?.objects() ?: emptyList()
                    if(pending.isEmpty()) item { Text("대기 중인 인증이 없습니다",color=Color.Gray) }
                    items(pending) { v -> VerificationDecision(v,busy,onRead={request("/admin/verifications/${v.getInt("id")}/evidence"){proof=Base64.decode(it.getString("evidence"),Base64.DEFAULT)}},onDecision={decision,note-> request("/admin/verifications/${v.getInt("id")}/decision","POST",json("decision" to decision,"note" to note)){request("/admin/queue"){queue=it}}}) }
                    item { Text("태움 신고·상담 공개 검토",fontWeight=FontWeight.Bold) }
                    items(queue.optJSONArray("posts")?.objects() ?: emptyList()) { p -> Tile {
                        Text(p.getString("title"),fontWeight=FontWeight.Bold); Text(p.getString("body"))
                        Row { Button(onClick={request("/admin/posts/${p.getInt("id")}/decision","POST",json("decision" to "approve")){request("/admin/queue"){queue=it}}}){Text("공개 승인")}; TextButton(onClick={request("/admin/posts/${p.getInt("id")}/decision","POST",json("decision" to "reject")){request("/admin/queue"){queue=it}}}){Text("반려")} }
                    } }
                    item { Text("콘텐츠 신고",fontWeight=FontWeight.Bold) }
                    items(queue.optJSONArray("reports")?.objects() ?: emptyList()) { r -> Tile {
                        Text("${r.getString("target_type")} #${r.getInt("target_id")}",fontWeight=FontWeight.Bold); Text(r.getString("reason")); Text(r.optString("content"),fontSize=13.sp); if(r.optInt("author")>0) TextButton(onClick={request("/admin/users/${r.getInt("author")}/suspend","POST",json()){message="작성자 계정의 이용을 제한했습니다"}}){Text("작성자 이용 제한")}
                        Row { Button(onClick={request("/admin/reports/${r.getInt("id")}/decision","POST",json("decision" to "remove")){request("/admin/queue"){queue=it}}}){Text("콘텐츠 삭제")}; TextButton(onClick={request("/admin/reports/${r.getInt("id")}/decision","POST",json("decision" to "dismiss")){request("/admin/queue"){queue=it}}}){Text("종결")} }
                    } }
                }
            }
        }
    }
    if(newCampaign) PlacementEditor(busy,placementError,{newCampaign=false;placementError=""}) { data ->
        placementError=""
        request("/admin/placements","POST",data,onError={placementError=it}) {
            newCampaign=false
            request("/admin/placements"){campaigns=it.getJSONArray("placements").objects()}
        }
    }
    if(composePost) PostEditor(board.ifEmpty { "career" },busy,{composePost=false}) { b,title,body ->
        request("/posts","POST",json("board" to b,"title" to title,"body" to body,"privacy_ack" to true)){composePost=false; board=b; loadPosts(b); message=if(b=="bullying") "비공개로 접수되었습니다" else "게시했어요"}
    }
    if(composeReview) ReviewEditor(busy,{composeReview=false}) { data -> hospital?.let { h ->request("/hospitals/${h.getString("id")}/reviews","POST",data){composeReview=false; loadReviews()} } }
    reportTarget?.let { (kind,id) -> ReportDialog(busy,{reportTarget=null}) { reason -> request("/reports","POST",json("target_type" to kind,"target_id" to id,"reason" to reason)){reportTarget=null; message="운영자에게 신고가 접수되었습니다"} } }
    if(confirmDelete) AlertDialog(onDismissRequest={confirmDelete=false},title={Text("계정을 삭제할까요?")},text={Text("계정·게시글·댓글·리뷰·연봉·인증자료가 삭제됩니다. 되돌릴 수 없습니다.")},confirmButton={Button(enabled=!busy,onClick={request("/account","DELETE"){Api.token=""; user=null; post=null; hospital=null; posts=emptyList(); confirmDelete=false}}){Text("영구 삭제")}},dismissButton={TextButton(onClick={confirmDelete=false}){Text("취소")}})
    proof?.let { bytes -> val bitmap=remember(bytes){
        val bounds=BitmapFactory.Options().apply{inJustDecodeBounds=true}
        BitmapFactory.decodeByteArray(bytes,0,bytes.size,bounds)
        if(bounds.outWidth<=0 || bounds.outHeight<=0 || bounds.outWidth.toLong()*bounds.outHeight>20_000_000L) null
        else BitmapFactory.decodeByteArray(bytes,0,bytes.size,BitmapFactory.Options().apply{inSampleSize=maxOf(1,maxOf(bounds.outWidth,bounds.outHeight)/1400)})
    }; AlertDialog(onDismissRequest={proof=null},title={Text("비공개 인증 증빙")},text={if(bitmap!=null) Image(bitmap.asImageBitmap(),"인증 검토용 증빙",Modifier.fillMaxWidth().heightIn(max=420.dp)) else Text("이미지를 열 수 없습니다. 승인하지 말고 재제출을 요청해주세요.")},confirmButton={TextButton(onClick={proof=null}){Text("닫기")}}) }
}

@Composable private fun Pill(text: String) { Surface(color=Soft,shape=RoundedCornerShape(8.dp)){Text(text,color=Mint,fontSize=11.sp,fontWeight=FontWeight.SemiBold,modifier=Modifier.padding(horizontal=9.dp,vertical=5.dp))} }
@Composable private fun Tile(content: @Composable ColumnScope.()->Unit) { Surface(color=Color.White,shape=RoundedCornerShape(22.dp),modifier=Modifier.fillMaxWidth()){Column(Modifier.padding(20.dp),verticalArrangement=Arrangement.spacedBy(12.dp),content=content)} }
@Composable private fun SectionTitle(title:String,action:String,onAction:(()->Unit)?=null) { Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically){Text(title,fontSize=20.sp,fontWeight=FontWeight.Bold,modifier=Modifier.weight(1f)); if(onAction!=null) TextButton(onClick=onAction){Text(action)} else Text(action,fontSize=12.sp,color=Color.Gray)} }
@Composable private fun EmptyCard(title:String,body:String) { Tile {Text(title,fontWeight=FontWeight.Bold); Text(body,fontSize=13.sp,color=Color.Gray)} }
@Composable private fun SponsorCard() { Surface(color=Soft,shape=RoundedCornerShape(20.dp)){Column(Modifier.fillMaxWidth().padding(20.dp),verticalArrangement=Arrangement.spacedBy(7.dp)){Text("광고 모집",fontSize=10.sp,color=Mint);Text("간호의 일상에 필요한 브랜드",fontWeight=FontWeight.Bold,fontSize=17.sp);Text("간호화 · 근무복 · 교육 | 실제 광고·정산은 미연동",fontSize=12.sp)}} }
@Composable private fun SearchBox(value:String,onChange:(String)->Unit,onSearch:()->Unit,label:String) { Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)){OutlinedTextField(value,onChange,label={Text(label)},singleLine=true,modifier=Modifier.weight(1f),shape=RoundedCornerShape(14.dp));Button(onClick=onSearch){Text("검색")}} }
@Composable private fun RegionSelector(region:String,onChange:(String)->Unit) { var open by remember{mutableStateOf(false)}; Box { OutlinedButton(onClick={open=true}){Text(if(region.isEmpty()) "전국 지역 ▾" else "$region ▾")};DropdownMenu(expanded=open,onDismissRequest={open=false}){listOf("","서울","경기","인천","강원","대전","세종","충남","충북","광주","전남","전북","대구","경북","부산","울산","경남","제주").forEach {r->DropdownMenuItem(text={Text(r.ifEmpty{"전국"})},onClick={open=false;onChange(r)})}} } }
@Composable private fun PostCard(post:JSONObject,onClick:()->Unit) { Card(onClick=onClick,colors=CardDefaults.cardColors(containerColor=Color.White),shape=RoundedCornerShape(22.dp)){Column(Modifier.padding(20.dp),verticalArrangement=Arrangement.spacedBy(10.dp)){Pill(BoardNames[post.getString("board")] ?: "라운지");Text(post.getString("title"),fontSize=17.sp,fontWeight=FontWeight.Bold);Text(post.getString("body"),maxLines=2,fontSize=13.sp,color=Color.Gray,lineHeight=21.sp);Row {Text(post.getString("nickname"),fontSize=11.sp,color=Color.Gray,modifier=Modifier.weight(1f));Text("♡ ${post.getInt("likes")}  댓글 ${post.getInt("comments")}",fontSize=11.sp,color=Mint)};if(post.getString("status")!="published") Text("검토 상태 · ${post.getString("status")}",fontSize=11.sp,color=Mint)}} }

@Composable private fun LoginPanel(busy:Boolean,onSubmit:(String,String,String,String,Boolean,Boolean)->Unit) {
    var register by remember{mutableStateOf(false)};var email by remember{mutableStateOf("")};var password by remember{mutableStateOf("")};var nickname by remember{mutableStateOf("")};var role by remember{mutableStateOf("student")};var consent by remember{mutableStateOf(false)}
    Column(Modifier.verticalScroll(rememberScrollState()).padding(24.dp),verticalArrangement=Arrangement.spacedBy(16.dp)) {
        Text("간호의 모든 순간에,\n당신 곁의 동료들.",fontSize=30.sp,fontWeight=FontWeight.Bold,lineHeight=40.sp)
        Text("간호학생과 현직 간호사를 위한 인증 커뮤니티",fontSize=14.sp,color=Color.Gray)
        OutlinedTextField(email,{email=it},label={Text("이메일")},singleLine=true,keyboardOptions=KeyboardOptions(keyboardType=KeyboardType.Email),modifier=Modifier.fillMaxWidth())
        OutlinedTextField(password,{password=it},label={Text("비밀번호 · 10자 이상")},singleLine=true,visualTransformation=PasswordVisualTransformation(),modifier=Modifier.fillMaxWidth())
        if(register){
            OutlinedTextField(nickname,{nickname=it},label={Text("닉네임 · 2~20자")},singleLine=true,modifier=Modifier.fillMaxWidth())
            Row(horizontalArrangement=Arrangement.spacedBy(12.dp)){FilterChip(role=="student",onClick={role="student"},label={Text("간호학과 학생")});FilterChip(role=="nurse",onClick={role="nurse"},label={Text("현직 간호사")})}
            Text("가입 후 소속·자격을 증빙하고 운영자 승인을 받아야 게시판을 이용할 수 있습니다. 이메일은 로그인용이며 공개되지 않습니다. 비밀번호는 해시로 저장됩니다. 서비스 탈퇴 시 작성 데이터와 인증자료를 삭제합니다.",fontSize=12.sp,lineHeight=20.sp)
            Row(verticalAlignment=Alignment.CenterVertically){Checkbox(consent,{consent=it});Text("이용규칙과 개인정보 처리 안내에 동의합니다",fontSize=12.sp)}
        }
        Button(enabled=!busy && (!register || consent),onClick={onSubmit(email,password,nickname,role,register,consent)},modifier=Modifier.fillMaxWidth().height(52.dp)){Text(if(register) "인증 회원가입" else "로그인")}
        TextButton(onClick={register=!register}){Text(if(register) "이미 계정이 있어요" else "처음이신가요? 회원가입")}
        if(BuildConfig.DEBUG) {
            HorizontalDivider();Text("개발 서버 연결",fontSize=12.sp,color=Color.Gray)
            OutlinedTextField(value=Api.baseUrl,onValueChange={},readOnly=true,label={Text("에뮬레이터 테스트 서버 · 고정")},singleLine=true,modifier=Modifier.fillMaxWidth())
            Text("Android Studio 에뮬레이터 전용 · 같은 PC에서 백엔드를 실행하세요.\n데모 DB로 실행한 경우에만 student@example.test / nurse@example.test / admin@example.test\n공통 비밀번호: DemoOnly!2026",fontSize=11.sp,color=Color.Gray)
        }
    }
}

@Composable private fun VerificationPanel(user:JSONObject,requests:List<JSONObject>,busy:Boolean,onRefresh:()->Unit,onDelete:()->Unit,onLogout:()->Unit,onSubmit:(String,ByteArray)->Unit) {
    var organization by remember{mutableStateOf("")};var file by remember{mutableStateOf<ByteArray?>(null)};var consent by remember{mutableStateOf(false)};var error by remember{mutableStateOf("")};val context=LocalContext.current
    val picker=rememberLauncherForActivityResult(ActivityResultContracts.GetContent()){uri->if(uri!=null){runCatching{context.contentResolver.openInputStream(uri)?.use{stream -> java.io.ByteArrayOutputStream().use { out ->
                    val buffer=ByteArray(8192)
                    while(out.size()<=2*1024*1024) { val count=stream.read(buffer,0,minOf(buffer.size,2*1024*1024+1-out.size())); if(count<0) break; out.write(buffer,0,count) }
                    out.toByteArray()
                }}}.onSuccess{bytes->if(bytes!=null && bytes.size<=2*1024*1024){file=bytes;error=""}else error="2MB 이하 이미지를 선택해주세요"}.onFailure{error="이미지를 읽을 수 없습니다"}}}
    Column(Modifier.verticalScroll(rememberScrollState()).padding(24.dp),verticalArrangement=Arrangement.spacedBy(15.dp)){
        Pill("가입 인증");Text("반가워요, ${user.getString("nickname")}님",fontSize=26.sp,fontWeight=FontWeight.Bold)
        Text(if(user.getString("role")=="student") "간호학과 소속과 현재 재학 여부를 확인해주세요." else "간호사 자격과 현재 재직 여부를 함께 확인해주세요.")
        Text("주민번호·주소·면허번호·사번은 가려주세요. 자격/재학/재직과 소속을 확인할 부분만 하나의 PNG/JPEG 이미지로 제출하세요. 승인·반려 시 즉시 삭제하고 미검토 이미지는 최대 7일 보관합니다.",fontSize=13.sp,lineHeight=22.sp)
        OutlinedTextField(organization,{organization=it},label={Text("학교·학과 또는 근무 병원")},modifier=Modifier.fillMaxWidth())
        OutlinedButton(onClick={picker.launch("image/*")}){Text(if(file==null) "가린 증빙 이미지 선택 · 최대 2MB" else "증빙 이미지 선택 완료")}
        if(error.isNotBlank())Text(error,color=Color.Red)
        Row(verticalAlignment=Alignment.CenterVertically){Checkbox(consent,{consent=it});Text("소속·자격 확인 목적의 증빙 검토와 보관에 동의",fontSize=12.sp)}
        Button(enabled=!busy && file!=null && consent && organization.length>=2,onClick={file?.let{onSubmit(organization,it)}}){Text("인증 신청")}
        requests.forEach{v->Tile{Text("${v.getString("organization")} · ${v.getString("status")}");if(v.optString("note").isNotBlank())Text(v.getString("note"),fontSize=13.sp)}}
        TextButton(onClick=onRefresh){Text("인증 상태 새로고침")};TextButton(onClick=onLogout){Text("로그아웃")};TextButton(onClick=onDelete){Text("가입 신청 및 계정 삭제")}
    }
}

@Composable private fun PostEditor(initial:String,busy:Boolean,onDismiss:()->Unit,onSubmit:(String,String,String)->Unit) {
    var board by remember{mutableStateOf(initial)};var title by remember{mutableStateOf("")};var body by remember{mutableStateOf("")};var ack by remember{mutableStateOf(false)};var expanded by remember{mutableStateOf(false)}
    AlertDialog(onDismissRequest=onDismiss,title={Text("라운지에 글쓰기")},text={Column(Modifier.verticalScroll(rememberScrollState()),verticalArrangement=Arrangement.spacedBy(10.dp)){
        Box{OutlinedButton(onClick={expanded=true}){Text(BoardNames[board] ?: "게시판 선택")};DropdownMenu(expanded,onDismissRequest={expanded=false}){BoardNames.forEach{(id,name)->DropdownMenuItem(text={Text(name)},onClick={board=id;expanded=false})}}}
        OutlinedTextField(title,{title=it},label={Text("제목 · 최대 100자")},modifier=Modifier.fillMaxWidth())
        OutlinedTextField(body,{body=it},label={Text("함께 나눌 이야기")},minLines=5,modifier=Modifier.fillMaxWidth())
        if(board=="bullying")Text("운영자 검토 전에는 비공개입니다. 외부 기관에 자동 신고되지 않습니다.",fontSize=12.sp,color=Mint)
        Row(verticalAlignment=Alignment.CenterVertically){Checkbox(ack,{ack=it});Text("환자·동료의 이름과 식별정보를 제외했습니다",fontSize=12.sp)}
    }},confirmButton={Button(enabled=!busy&&ack&&title.length in 2..100&&body.length in 5..5000,onClick={onSubmit(board,title,body)}){Text(if(board=="bullying") "비공개 접수" else "게시")}},dismissButton={TextButton(onClick=onDismiss){Text("취소")}})
}

@Composable private fun ReviewEditor(busy:Boolean,onDismiss:()->Unit,onSubmit:(JSONObject)->Unit) {
    var body by remember{mutableStateOf("")};var rating by remember{mutableStateOf("4")};var experience by remember{mutableStateOf("")};var salary by remember{mutableStateOf("")};var year by remember{mutableStateOf(LocalDate.now().year.toString())};var basis by remember{mutableStateOf("total")};var ack by remember{mutableStateOf(false)}
    val valid=rating.toIntOrNull() in 1..5 && experience.toIntOrNull() in 1..45 && salary.toIntOrNull() in 1000..30000 && year.toIntOrNull() in (LocalDate.now().year-5)..LocalDate.now().year && body.length in 10..3000
    AlertDialog(onDismissRequest=onDismiss,title={Text("병원 리뷰·연봉 공유")},text={Column(Modifier.verticalScroll(rememberScrollState()),verticalArrangement=Arrangement.spacedBy(10.dp)){
        Text("본인의 실제 경험만 작성해주세요. 급여는 동일 집단 3건 이상일 때만 집계 공개합니다.",fontSize=12.sp)
        listOf(Triple("평점 · 1~5",rating,{v:String->rating=v}),Triple("간호 경력 · 몇 년차인가요?",experience,{v:String->experience=v}),Triple("급여 기준연도",year,{v:String->year=v}),Triple("세전 연봉 · 만원/년",salary,{v:String->salary=v})).forEach{(label,value,setter)->OutlinedTextField(value,setter,label={Text(label)},singleLine=true,keyboardOptions=KeyboardOptions(keyboardType=KeyboardType.Number),modifier=Modifier.fillMaxWidth())}
        Row(horizontalArrangement=Arrangement.spacedBy(6.dp)){FilterChip(basis=="base",onClick={basis="base"},label={Text("기본급")});FilterChip(basis=="total",onClick={basis="total"},label={Text("수당·상여 포함")})}
        OutlinedTextField(body,{body=it},label={Text("근무 경험 · 10자 이상")},minLines=4,modifier=Modifier.fillMaxWidth())
        Row(verticalAlignment=Alignment.CenterVertically){Checkbox(ack,{ack=it});Text("사실에 기반하며 식별정보를 제외했습니다",fontSize=12.sp)}
    }},confirmButton={Button(enabled=!busy&&valid&&ack,onClick={onSubmit(json("rating" to rating.toInt(),"experience" to experience.toInt(),"salary_year" to year.toInt(),"annual_salary" to salary.toInt(),"salary_basis" to basis,"body" to body,"privacy_ack" to true))}){Text("등록")}},dismissButton={TextButton(onClick=onDismiss){Text("취소")}})
}
@Composable private fun CommentComposer(busy:Boolean,onSubmit:(String)->Unit) {var body by remember{mutableStateOf("")};Column(verticalArrangement=Arrangement.spacedBy(8.dp)){OutlinedTextField(body,{body=it},label={Text("서로 존중하는 댓글")},modifier=Modifier.fillMaxWidth());Button(enabled=!busy&&body.isNotBlank(),onClick={onSubmit(body);body=""}){Text("댓글 등록")}} }
@Composable private fun ReportDialog(busy:Boolean,onDismiss:()->Unit,onSubmit:(String)->Unit) {var reason by remember{mutableStateOf("")};AlertDialog(onDismissRequest=onDismiss,title={Text("운영자에게 신고")},text={OutlinedTextField(reason,{reason=it},label={Text("개인정보·괴롭힘 등 신고 사유")},minLines=3)},confirmButton={Button(enabled=!busy&&reason.length in 3..500,onClick={onSubmit(reason)}){Text("신고 접수")}},dismissButton={TextButton(onClick=onDismiss){Text("취소")}}) }
@Composable private fun VerificationDecision(v:JSONObject,busy:Boolean,onRead:()->Unit,onDecision:(String,String)->Unit) {var note by remember{mutableStateOf("")};Tile{Text("${v.getString("nickname")} · ${v.getString("role")}",fontWeight=FontWeight.Bold);Text(v.getString("organization"));TextButton(onClick=onRead){Text("비공개 증빙 열기")};OutlinedTextField(note,{note=it},label={Text("자격·소속 확인 결과 또는 반려 사유")});Row{Button(enabled=!busy&&note.length>=2,onClick={onDecision("approve",note)}){Text("인증 승인")};TextButton(enabled=!busy&&note.length>=2,onClick={onDecision("reject",note)}){Text("반려")}}} }

@Composable private fun PlacementEditor(busy:Boolean,serverError:String,onDismiss:()->Unit,onSubmit:(JSONObject)->Unit) {
    var kind by remember { mutableStateOf("sponsor") }
    var audience by remember { mutableStateOf("all") }
    var sponsor by remember { mutableStateOf("") }
    var title by remember { mutableStateOf("") }
    var body by remember { mutableStateOf("") }
    var url by remember { mutableStateOf("") }
    var fee by remember { mutableStateOf("") }
    var days by remember { mutableStateOf("30") }
    var attempted by remember { mutableStateOf(false) }
    val form = PlacementForm(sponsor,title,body,url,fee,days)
    val errors = form.errors()
    AlertDialog(
        onDismissRequest={if(!busy) onDismiss()},
        title={Text("직접 광고·채용 구좌 등록")},
        text={Column(Modifier.verticalScroll(rememberScrollState()),verticalArrangement=Arrangement.spacedBy(9.dp)) {
            Text("모든 항목은 필수입니다. 무료 테스트 구좌의 계약금액은 0원으로 입력하세요. 실제 결제가 발생하지 않습니다.",fontSize=12.sp)
            if(serverError.isNotBlank()) Text(serverError,color=MaterialTheme.colorScheme.error,fontSize=13.sp)
            if(attempted && errors.isNotEmpty()) {
                Text("입력 내용을 확인해주세요.",fontWeight=FontWeight.Bold,color=MaterialTheme.colorScheme.error)
                errors.values.forEach { Text("• $it",fontSize=12.sp,color=MaterialTheme.colorScheme.error) }
            }
            Row {
                FilterChip(kind=="sponsor",onClick={kind="sponsor"},enabled=!busy,label={Text("스폰서 광고")})
                FilterChip(kind=="job",onClick={kind="job"},enabled=!busy,label={Text("유료 채용")})
            }
            Row {
                listOf("all" to "전체","student" to "학생","nurse" to "현직자").forEach { (id,label) ->
                    FilterChip(audience==id,onClick={audience=id},enabled=!busy,label={Text(label)})
                }
            }
            OutlinedTextField(sponsor,{sponsor=it},enabled=!busy,label={Text("광고주·병원명 *")},singleLine=true,isError=attempted && "sponsor" in errors,supportingText={Text("2~80자")},modifier=Modifier.fillMaxWidth())
            OutlinedTextField(title,{title=it},enabled=!busy,label={Text("제목 *")},singleLine=true,isError=attempted && "title" in errors,supportingText={Text("2~100자")},modifier=Modifier.fillMaxWidth())
            OutlinedTextField(body,{body=it},enabled=!busy,label={Text("안내 내용 *")},minLines=3,isError=attempted && "body" in errors,supportingText={Text("5~1,000자")},modifier=Modifier.fillMaxWidth())
            OutlinedTextField(url,{url=it},enabled=!busy,label={Text("HTTPS 상세 페이지 *")},singleLine=true,isError=attempted && "url" in errors,keyboardOptions=KeyboardOptions(keyboardType=KeyboardType.Uri),supportingText={Text("예: https://example.org")},modifier=Modifier.fillMaxWidth())
            OutlinedTextField(fee,{fee=it},enabled=!busy,label={Text("계약금액 · 원 *")},singleLine=true,isError=attempted && "fee" in errors,keyboardOptions=KeyboardOptions(keyboardType=KeyboardType.Number),supportingText={Text("무료는 0 · 예: 100,000 · 최대 1억 원")},modifier=Modifier.fillMaxWidth())
            OutlinedTextField(days,{days=it},enabled=!busy,label={Text("노출 기간 · 일 *")},singleLine=true,isError=attempted && "days" in errors,keyboardOptions=KeyboardOptions(keyboardType=KeyboardType.Number),supportingText={Text("1~90일")},modifier=Modifier.fillMaxWidth())
        }},
        confirmButton={Button(enabled=!busy,onClick={
            attempted=true
            if(errors.isEmpty()) {
                val value=form.normalized()
                onSubmit(json("kind" to kind,"audience" to audience,"sponsor" to value.sponsor,"title" to value.title,"body" to value.body,"url" to value.url,"fee" to form.feeValue()!!,"days" to form.daysValue()!!))
            }
        }){Text(if(busy) "처리 중…" else "구좌 등록")}},
        dismissButton={TextButton(enabled=!busy,onClick=onDismiss){Text("취소")}},
    )
}
